"""Code registry of the tool capabilities exposed to the model.

The database only stores capability *names* on an ``AgentProfile`` (see R4 in
``docs/service-layer-design.md``); descriptions, JSON schemas and required
scopes live here so they can never drift from the executor implementation.
"""

from collections.abc import Iterable
from typing import Any

from app.domain import Scope, Species, ToolCapability

_SPECIES_VALUES: list[str | None] = [species.value for species in Species] + [None]

FIND_VETERINARIANS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "radius_meters": {
            "type": ["integer", "null"],
            "description": "Radio de búsqueda en metros. null usa 5000.",
        },
        "limit": {
            "type": ["integer", "null"],
            "description": "Número máximo de veterinarias. null usa 5.",
        },
        "open_now": {
            "type": ["boolean", "null"],
            "description": "true limita a veterinarias abiertas ahora. null no filtra.",
        },
    },
    "required": ["radius_meters", "limit", "open_now"],
    "additionalProperties": False,
}

LIST_SOCIAL_ACCOUNTS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "zone": {
            "type": ["string", "null"],
            "description": "Ciudad o barrio. null usa la ubicación de la sesión si existe.",
        },
        "species": {
            "type": ["string", "null"],
            "enum": _SPECIES_VALUES,
            "description": "Especie de interés. null no filtra.",
        },
    },
    "required": ["zone", "species"],
    "additionalProperties": False,
}

QUERY_PET_CARE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "description": "Consulta en lenguaje natural sobre el cuidado de una mascota.",
        },
        "species": {
            "type": ["string", "null"],
            "enum": _SPECIES_VALUES,
            "description": "Especie de interés. null no filtra.",
        },
    },
    "required": ["query", "species"],
    "additionalProperties": False,
}

FIND_VETERINARIANS = ToolCapability(
    name="find_veterinarians",
    description=(
        "Busca veterinarias cerca de la ubicación del adoptante. "
        "Devuelve nombre, dirección, distancia, horario, teléfono y enlace de mapas."
    ),
    parameters_schema=FIND_VETERINARIANS_SCHEMA,
    required_scopes=frozenset({Scope.FIND_VETERINARIANS}),
)

LIST_SOCIAL_ACCOUNTS = ToolCapability(
    name="list_social_accounts",
    description=(
        "Busca cuentas públicas de redes sociales que publican mascotas en "
        "adopción para una zona y especie. Si no hay cuentas en la base local, "
        "consulta resultados web públicos; esos perfiles no están verificados "
        "de forma independiente."
    ),
    parameters_schema=LIST_SOCIAL_ACCOUNTS_SCHEMA,
    required_scopes=frozenset({Scope.LIST_SOCIAL_ACCOUNTS}),
)

QUERY_PET_CARE = ToolCapability(
    name="query_pet_care",
    description=(
        "Consulta la base de conocimiento de cuidado de mascotas. El perfil del "
        "hogar se inyecta automáticamente desde la sesión."
    ),
    parameters_schema=QUERY_PET_CARE_SCHEMA,
    required_scopes=frozenset({Scope.QUERY_PET_CARE}),
)

CAPABILITY_REGISTRY: dict[str, ToolCapability] = {
    capability.name: capability
    for capability in (
        FIND_VETERINARIANS,
        LIST_SOCIAL_ACCOUNTS,
        QUERY_PET_CARE,
    )
}

_CAPABILITY_ALIASES = {
    "find_adoption_centers": "find_veterinarians",
}


def resolve_capabilities(names: Iterable[str]) -> list[ToolCapability]:
    """Resolve persisted capability names against the code registry.

    Unknown names are ignored so a profile can reference a capability that has
    been removed without breaking the whole turn.
    """
    resolved: list[ToolCapability] = []
    seen: set[str] = set()
    for name in names:
        canonical_name = _CAPABILITY_ALIASES.get(name, name)
        if canonical_name in seen:
            continue
        capability = CAPABILITY_REGISTRY.get(canonical_name)
        if capability is not None:
            resolved.append(capability)
            seen.add(canonical_name)
    return resolved
