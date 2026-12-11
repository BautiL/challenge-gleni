"""Pet adoption tool executor: the ``ToolExecutorPort`` implementation.

It validates the arguments the model produced, injects the session-derived
context (location and household are never model parameters) and translates the
domain read models into JSON-serializable payloads for ``TOOL`` messages.

Expected failures (invalid arguments, missing location, provider not
configured) are returned as ``ToolExecutionResult(succeeded=False)`` so the
model can recover; unexpected exceptions are caught by the orchestrator.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.domain import (
    CareGuideline,
    PetCareSearchProviderError,
    SocialSearchProviderError,
    SocialAdoptionAccount,
    Species,
    ToolExecutionContext,
    ToolExecutionResult,
    ToolInvocation,
    VeterinaryClinic,
)
from app.domain.exceptions import VeterinaryProviderError
from app.domain.ports import (
    PetCareKnowledgePort,
    PetCareSearchPort,
    SocialAccountRepository,
    SocialAccountSearchPort,
    VeterinaryClinicFinderPort,
)

DEFAULT_RADIUS_METERS = 5000
MIN_RADIUS_METERS = 500
MAX_RADIUS_METERS = 50000
DEFAULT_LIMIT = 5
MIN_LIMIT = 1
MAX_LIMIT = 10
MAX_CARE_QUERY_CHARS = 500
MAX_GUIDELINES = 5
MAX_GUIDELINE_CONTENT_CHARS = 1200
MAX_SOCIAL_ACCOUNTS = 5

logger = logging.getLogger(__name__)

_ToolHandler = Callable[[dict[str, Any], ToolExecutionContext], Awaitable[dict[str, Any]]]


class _ToolError(Exception):
    """An expected tool failure that becomes a structured error payload."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class PetAdoptionToolExecutor:
    """Executes the three adoption tools against their outbound ports."""

    def __init__(
        self,
        *,
        social_accounts: SocialAccountRepository,
        pet_care_knowledge: PetCareKnowledgePort,
        social_account_search: SocialAccountSearchPort | None = None,
        veterinary_clinic_finder: VeterinaryClinicFinderPort | None = None,
        pet_care_search: PetCareSearchPort | None = None,
    ) -> None:
        self._social_accounts = social_accounts
        self._social_account_search = social_account_search
        self._pet_care_knowledge = pet_care_knowledge
        self._pet_care_search = pet_care_search
        self._veterinary_clinic_finder = veterinary_clinic_finder
        # The orchestrator launches every tool concurrently with
        # ``asyncio.gather``, but the request-scoped ``AsyncSession`` shared by
        # the read repositories is not safe for concurrent use. DB-bound
        # handlers therefore serialize on this lock; external I/O (the maps
        # finder) still runs concurrently.
        self._db_lock = asyncio.Lock()
        self._handlers: dict[str, _ToolHandler] = {
            "find_veterinarians": self._find_veterinarians,
            "list_social_accounts": self._list_social_accounts,
            "query_pet_care": self._query_pet_care,
        }

    async def execute(
        self,
        invocation: ToolInvocation,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        """Validate and run one tool invocation."""
        started_at = time.perf_counter()
        handler = self._handlers.get(invocation.tool_name)
        if handler is None:
            return self._failure(
                "UNKNOWN_TOOL",
                f"La herramienta '{invocation.tool_name}' no existe.",
                started_at,
            )
        try:
            output = await handler(invocation.arguments, context)
        except _ToolError as exc:
            return self._failure(exc.code, exc.message, started_at)
        except VeterinaryProviderError as exc:
            logger.warning("Veterinary provider failed: %s", exc)
            return self._failure("TOOL_EXECUTION_ERROR", str(exc), started_at)
        except SocialSearchProviderError as exc:
            logger.warning("Social-account search provider failed: %s", exc)
            return self._failure("TOOL_EXECUTION_ERROR", str(exc), started_at)
        except PetCareSearchProviderError as exc:
            logger.warning("Pet-care search provider failed: %s", exc)
            return self._failure("TOOL_EXECUTION_ERROR", str(exc), started_at)
        except Exception as exc:  # defensive: never leak a handler exception
            logger.exception(
                "Unexpected failure executing tool '%s'", invocation.tool_name
            )
            return self._failure(
                "TOOL_EXECUTION_ERROR",
                str(exc) or f"La herramienta '{invocation.tool_name}' falló.",
                started_at,
            )
        return ToolExecutionResult(
            succeeded=True,
            output=output,
            latency_ms=self._elapsed_ms(started_at),
        )

    async def _find_veterinarians(
        self, arguments: dict[str, Any], context: ToolExecutionContext
    ) -> dict[str, Any]:
        radius_meters = self._optional_int(
            arguments.get("radius_meters"), DEFAULT_RADIUS_METERS, "radius_meters"
        )
        limit = self._optional_int(arguments.get("limit"), DEFAULT_LIMIT, "limit")
        open_now = arguments.get("open_now")

        if not MIN_RADIUS_METERS <= radius_meters <= MAX_RADIUS_METERS:
            raise _ToolError(
                "INVALID_ARGUMENTS",
                f"'radius_meters' debe estar entre {MIN_RADIUS_METERS} y "
                f"{MAX_RADIUS_METERS}.",
            )
        if not MIN_LIMIT <= limit <= MAX_LIMIT:
            raise _ToolError(
                "INVALID_ARGUMENTS",
                f"'limit' debe estar entre {MIN_LIMIT} y {MAX_LIMIT}.",
            )
        if open_now is not None and not isinstance(open_now, bool):
            raise _ToolError("INVALID_ARGUMENTS", "'open_now' debe ser booleano o null.")
        if context.location is None:
            raise _ToolError(
                "LOCATION_REQUIRED",
                "Necesito la ubicación del adoptante para buscar veterinarias.",
            )
        if self._veterinary_clinic_finder is None:
            raise _ToolError(
                "FINDER_UNAVAILABLE",
                "El proveedor de veterinarias no está configurado.",
            )

        veterinarians = await self._veterinary_clinic_finder.find_nearby(
            context.location, radius_meters, limit
        )
        if open_now is True:
            veterinarians = [
                clinic for clinic in veterinarians if clinic.is_open_now
            ]
        return {
            "veterinarians": [
                self._veterinarian_to_dict(clinic) for clinic in veterinarians
            ],
            "count": len(veterinarians),
        }

    async def _list_social_accounts(
        self, arguments: dict[str, Any], context: ToolExecutionContext
    ) -> dict[str, Any]:
        raw_zone = arguments.get("zone")
        if raw_zone is not None and not isinstance(raw_zone, str):
            raise _ToolError("INVALID_ARGUMENTS", "'zone' debe ser texto o null.")
        zone = raw_zone.strip() if isinstance(raw_zone, str) else None
        if zone == "":
            raise _ToolError("INVALID_ARGUMENTS", "'zone' no puede estar vacío.")
        if zone is None and context.location is not None:
            zone = context.location.neighborhood_or_city
            if zone is not None:
                zone = zone.strip() or None

        species = self._parse_species(arguments.get("species"))
        async with self._db_lock:
            accounts = await self._social_accounts.find_by_zone_and_species(zone, species)
        if accounts:
            return {
                "accounts": [self._account_to_dict(account) for account in accounts],
                "count": len(accounts),
                "source": "curated_database",
            }
        if zone is None:
            raise _ToolError(
                "ZONE_REQUIRED",
                "Necesito una ciudad o barrio para buscar cuentas públicas de adopción.",
            )
        if self._social_account_search is None:
            raise _ToolError(
                "SEARCH_UNAVAILABLE",
                "La búsqueda pública no está configurada. Configurá TAVILY_API_KEY "
                "para encontrar cuentas en redes sociales.",
            )
        accounts = await self._social_account_search.search_accounts(
            zone, species, MAX_SOCIAL_ACCOUNTS
        )
        return {
            "accounts": [self._account_to_dict(account) for account in accounts],
            "count": len(accounts),
            "source": "public_web_search",
        }

    async def _query_pet_care(
        self, arguments: dict[str, Any], context: ToolExecutionContext
    ) -> dict[str, Any]:
        raw_query = arguments.get("query")
        if not isinstance(raw_query, str) or not raw_query.strip():
            raise _ToolError("INVALID_ARGUMENTS", "'query' debe ser un texto no vacío.")
        query = raw_query.strip()
        if len(query) > MAX_CARE_QUERY_CHARS:
            raise _ToolError(
                "INVALID_ARGUMENTS",
                f"'query' no puede superar {MAX_CARE_QUERY_CHARS} caracteres.",
            )

        species = self._parse_species(arguments.get("species"))
        async with self._db_lock:
            guidelines = await self._pet_care_knowledge.search_guidelines(
                query, species, context.household
            )
        if not guidelines:
            if self._pet_care_search is None:
                raise _ToolError(
                    "CARE_SEARCH_UNAVAILABLE",
                    "No hay guías locales y la búsqueda pública no está configurada.",
                )
            discovered = await self._pet_care_search.search_guidelines(
                query, species, MAX_GUIDELINES
            )
            async with self._db_lock:
                await self._pet_care_knowledge.save_guidelines(discovered)
            guidelines = discovered
        limited = guidelines[:MAX_GUIDELINES]
        return {
            "guidelines": [self._guideline_to_dict(guideline) for guideline in limited],
            "count": len(limited),
        }

    @staticmethod
    def _optional_int(value: Any, default: int, name: str) -> int:
        if value is None:
            return default
        if isinstance(value, bool) or not isinstance(value, int):
            raise _ToolError("INVALID_ARGUMENTS", f"'{name}' debe ser entero o null.")
        return value

    @staticmethod
    def _parse_species(value: Any) -> Species | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise _ToolError("INVALID_ARGUMENTS", "'species' debe ser texto o null.")
        try:
            return Species(value)
        except ValueError as exc:
            allowed = ", ".join(species.value for species in Species)
            raise _ToolError(
                "INVALID_ARGUMENTS", f"'species' debe ser uno de: {allowed}."
            ) from exc

    @staticmethod
    def _veterinarian_to_dict(clinic: VeterinaryClinic) -> dict[str, Any]:
        return {
            "name": clinic.name,
            "address": clinic.address,
            "distance_km": round(clinic.distance_km, 2),
            "is_open_now": clinic.is_open_now,
            "rating": clinic.rating,
            "phone_number": clinic.phone_number,
            "maps_url": clinic.maps_url,
        }

    @staticmethod
    def _account_to_dict(account: SocialAdoptionAccount) -> dict[str, Any]:
        return {
            "platform": account.platform.value,
            "handle": account.handle,
            "display_name": account.display_name,
            "profile_url": account.profile_url,
            "zone": account.zone,
            "species_focus": [species.value for species in account.species_focus],
            "is_verified": account.is_verified,
        }

    @staticmethod
    def _guideline_to_dict(guideline: CareGuideline) -> dict[str, Any]:
        content = guideline.content
        if len(content) > MAX_GUIDELINE_CONTENT_CHARS:
            content = content[: MAX_GUIDELINE_CONTENT_CHARS - 1] + "…"
        return {
            "id": guideline.id,
            "species": guideline.species.value,
            "topic": guideline.topic,
            "content": content,
            "source": guideline.source,
        }

    @staticmethod
    def _elapsed_ms(started_at: float) -> int:
        return int((time.perf_counter() - started_at) * 1000)

    @classmethod
    def _failure(
        cls, code: str, message: str, started_at: float
    ) -> ToolExecutionResult:
        return ToolExecutionResult.failure(
            error=code,
            message=message,
            latency_ms=cls._elapsed_ms(started_at),
        )
