"""Build the prompts sent to the conversation LLM."""

from app.application.services.history import HistoryPolicy
from app.application.services.prompts import (
    FEW_SHOT_EXAMPLES,
    SOURCE_CITATION_INSTRUCTION,
)
from app.domain import (
    AgentProfile,
    Conversation,
    DwellingType,
    HouseholdProfile,
    Message,
    Role,
)

_DWELLING_TYPE_LABELS = {
    DwellingType.SMALL_APARTMENT: "departamento pequeño",
    DwellingType.LARGE_APARTMENT: "departamento amplio",
    DwellingType.HOUSE_NO_YARD: "casa sin patio",
    DwellingType.HOUSE_WITH_YARD: "casa con patio",
}


class PromptBuilder:
    """Compose system prompts and authoritative context overrides."""

    @staticmethod
    def build_system_prompt(
        profile: AgentProfile,
        conversation: Conversation,
        *,
        include_rolling_summary: bool = True,
    ) -> str:
        profile_prompt = profile.system_prompt.strip()
        profile_prompt = profile_prompt.replace(
            "find_adoption_centers", "find_veterinarians"
        )
        profile_prompt = profile_prompt.replace(
            "refugios o centros cercanos", "veterinarias cercanas"
        )
        profile_prompt = profile_prompt.replace("centros de adopción", "veterinarias")
        profile_prompt = profile_prompt.replace(
            "No inventes centros", "No inventes veterinarias"
        )
        parts = [profile_prompt]
        if "Ejemplos few-shot:" not in profile_prompt:
            parts.append(FEW_SHOT_EXAMPLES.strip())
        parts.append(
            "Para buscar veterinarias cercanas, usá la herramienta "
            "find_veterinarians."
        )
        parts.append(SOURCE_CITATION_INSTRUCTION)
        if include_rolling_summary and conversation.rolling_summary:
            parts.append(
                "Resumen de la conversación hasta ahora:\n"
                + conversation.rolling_summary.strip()
            )

        location = conversation.adopter_context.location
        if location is None:
            parts.append(
                "No hay una ubicación guardada en el contexto del adoptante. "
                "Si una herramienta necesita una ubicación, pedísela antes de usarla."
            )
        else:
            parts.append(
                "Hay una ubicación guardada en el contexto del adoptante. "
                "Usala automáticamente para las herramientas que la necesiten; "
                "no le pidas que la indique de nuevo. Las coordenadas no se "
                "incluyen en este mensaje."
            )
            if location.neighborhood_or_city:
                parts.append(
                    f"El adoptante se encuentra en {location.neighborhood_or_city}."
                )

        household = conversation.adopter_context.household
        if household is None:
            parts.append(
                "No hay datos del hogar guardados. Si son necesarios para una "
                "recomendación, pedí únicamente los datos que falten."
            )
        else:
            household_facts = PromptBuilder._household_facts(household)
            if household_facts:
                parts.append(
                    "Datos del hogar compartidos para orientar recomendaciones "
                    "de compatibilidad:\n- "
                    + "\n- ".join(household_facts)
                    + "\nUsá estos datos y no vuelvas a preguntarlos. Si necesitás "
                    "más información, preguntá solo por los datos que falten."
                )
            else:
                parts.append(
                    "Hay un perfil del hogar guardado, pero no contiene datos "
                    "completos. Si son necesarios para una recomendación, pedí "
                    "únicamente los datos que falten."
                )

        parts.append(
            "El perfil actual del hogar es la fuente de verdad. Si cambió respecto "
            "de respuestas anteriores, ignorá esas recomendaciones antiguas y "
            "recalculá la respuesta usando únicamente el perfil actual."
        )
        return "\n\n".join(part for part in parts if part)

    @staticmethod
    def build_llm_messages(
        *,
        system_prompt: str,
        conversation: Conversation,
        history_policy: HistoryPolicy,
    ) -> list[Message]:
        return [
            Message(
                sequence_number=0,
                role=Role.SYSTEM,
                content=system_prompt,
            ),
            *history_policy.trim(conversation.messages),
            Message(
                sequence_number=0,
                role=Role.SYSTEM,
                content=PromptBuilder.build_context_override(conversation),
            ),
        ]

    @staticmethod
    def build_context_override(conversation: Conversation) -> str:
        household = conversation.adopter_context.household
        if household is None:
            return (
                "CONTEXTO ACTUAL AUTORITATIVO: no hay perfil del hogar. "
                "Ignorá recomendaciones anteriores que dependan de un hogar "
                "que ya no está definido."
            )

        facts = PromptBuilder._context_override_facts(household)
        return (
            "CONTEXTO ACTUAL AUTORITATIVO DEL HOGAR: "
            + ("; ".join(facts) if facts else "perfil incompleto")
            + ". Recalculá la recomendación con estos datos. "
            "Ignorá cualquier recomendación anterior incompatible."
        )

    @staticmethod
    def _household_facts(household: HouseholdProfile) -> list[str]:
        facts: list[str] = []
        if household.dwelling_type is not None:
            facts.append(
                f"Tipo de vivienda: {_DWELLING_TYPE_LABELS[household.dwelling_type]}."
            )
        if household.has_children is not None:
            facts.append(
                f"Conviven niños: {'sí' if household.has_children else 'no'}."
            )
        if household.has_other_pets is not None:
            facts.append(
                f"Hay otras mascotas: {'sí' if household.has_other_pets else 'no'}."
            )
        if household.daily_hours_alone is not None:
            facts.append(
                f"La mascota estaría sola {household.daily_hours_alone} "
                "horas al día."
            )
        return facts

    @staticmethod
    def _context_override_facts(household: HouseholdProfile) -> list[str]:
        facts: list[str] = []
        if household.dwelling_type is not None:
            facts.append(
                f"vivienda: {_DWELLING_TYPE_LABELS[household.dwelling_type]}"
            )
        if household.has_children is not None:
            facts.append(
                "niños: " + ("sí" if household.has_children else "no")
            )
        if household.has_other_pets is not None:
            facts.append(
                "otras mascotas: "
                + ("sí" if household.has_other_pets else "no")
            )
        if household.daily_hours_alone is not None:
            facts.append(f"horas sola por día: {household.daily_hours_alone}")
        return facts
