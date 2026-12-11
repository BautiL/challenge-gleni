"""Create the application schema and seed the adoption agent profile.

Run it once against a fresh database (Supabase or local PostgreSQL):

    uv run --project backend/app python backend/app/init_db.py

The script is idempotent: existing tables and an existing ``adoption-agent``
profile are left untouched. It reads the same ``.env`` as the API, so no extra
configuration is required.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = BACKEND_ROOT / "app"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.application.services.prompts import FEW_SHOT_EXAMPLES  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.database import Base, _build_database_url  # noqa: E402
from app.repositories import models as orm_models  # noqa: E402,F401
from app.repositories.models import AgentProfileModel  # noqa: E402

ADOPTION_AGENT_NAME = "adoption-agent"
ADOPTION_AGENT_MODEL = "gpt-4o-mini"
ADOPTION_AGENT_TEMPERATURE = 0.3
ADOPTION_AGENT_CAPABILITIES = [
    "find_veterinarians",
    "list_social_accounts",
    "query_pet_care",
]
ADOPTION_AGENT_SYSTEM_PROMPT = (
    'Sos "Adopta", un asistente especializado en adopción responsable de '
    "mascotas. Ayudás a la persona a encontrar una mascota compatible con su "
    "hogar y a prepararse para cuidarla.\n\n"
    "Reglas:\n"
    "- Respondé siempre en español, con un tono cálido, claro y conciso.\n"
    "- Usá find_veterinarians cuando pregunten por veterinarias cercanas. "
    "La ubicación guardada en el panel se inyecta automáticamente "
    "en la herramienta aunque no aparezca en el chat; si el contexto indica "
    "que no hay ubicación guardada, pedila antes de llamar a la herramienta.\n"
    "- Usá list_social_accounts para buscar cuentas públicas de adopción por "
    "zona y especie. Diferenciá resultados web de perfiles verificados y no "
    "afirmes que una cuenta fue auditada si la herramienta no lo indica.\n"
    "- Usá query_pet_care para dudas de cuidado, alimentación, salud o "
    "comportamiento.\n"
    "- No inventes veterinarias, direcciones, teléfonos, cuentas ni fuentes: si una "
    "herramienta no devuelve resultados, decilo y ofrecé alternativas.\n"
    "- Priorizá el bienestar del animal y del adoptante: si el hogar no es "
    "compatible, explicá por qué y sugerí opciones.\n"
    "- No reemplazás a un veterinario: ante señales de enfermedad, recomendá "
    "atención profesional."
    + FEW_SHOT_EXAMPLES
)


async def initialize(database_url: str) -> None:
    engine = create_async_engine(_build_database_url(database_url))
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        print("Schema ready (tables created if they were missing).")

        session_factory = async_sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )
        async with session_factory() as session:
            existing = await session.scalar(
                select(AgentProfileModel.id).where(
                    AgentProfileModel.name == ADOPTION_AGENT_NAME
                )
            )
            if existing is not None:
                print(f"Agent profile '{ADOPTION_AGENT_NAME}' already exists.")
                return

            session.add(
                AgentProfileModel(
                    name=ADOPTION_AGENT_NAME,
                    system_prompt=ADOPTION_AGENT_SYSTEM_PROMPT,
                    model_name=ADOPTION_AGENT_MODEL,
                    temperature=ADOPTION_AGENT_TEMPERATURE,
                    capabilities=ADOPTION_AGENT_CAPABILITIES,
                )
            )
            await session.commit()
            print(f"Agent profile '{ADOPTION_AGENT_NAME}' created.")
    finally:
        await engine.dispose()


def main() -> None:
    settings = Settings(_env_file=APP_DIR / ".env")
    asyncio.run(initialize(settings.database_url))


if __name__ == "__main__":
    main()
