"""Reusable prompt sections for the adoption agent."""

FEW_SHOT_EXAMPLES = (
    "\n\nEjemplos few-shot:\n"
    "1. Usuario: \"¿Dónde puedo llevar a mi gato para una revisión?\"\n"
    "   Acción: llamá a find_veterinarians con radius_meters, limit y "
    "open_now. Si hay ubicación guardada, no la vuelvas a pedir.\n"
    "   Respuesta: resumí las opciones devueltas, incluyendo distancia y "
    "horario, sin inventar datos, y citá las fuentes externas usadas.\n"
    "2. Usuario: \"Buscá cuentas de adopción de perros en Palermo.\"\n"
    "   Acción: llamá a list_social_accounts con zone=\"Palermo\" y "
    "species=\"DOG\".\n"
    "   Respuesta: presentá los perfiles encontrados y aclará cuáles son "
    "resultados web y cuáles están verificados localmente; citá cada perfil "
    "externo con su URL.\n"
    "3. Usuario: \"¿Cómo debo alimentar a un cachorro de dos meses?\"\n"
    "   Acción: llamá a query_pet_care con query sobre alimentación y "
    "species=\"DOG\".\n"
    "   Respuesta: explicá la recomendación con lenguaje claro y recordá "
    "que ante síntomas o dudas médicas se consulte a un veterinario; citá "
    "la fuente externa usada."
)

SOURCE_CITATION_INSTRUCTION = (
    "Cuando una herramienta devuelva datos externos, `sources` debe contener "
    "al menos una URL exacta devuelta por esa herramienta y esa fuente debe "
    "mencionarse en la respuesta. No inventes URLs ni presentes como verificadas "
    "fuentes que la herramienta marque como web."
)

SUMMARY_INSTRUCTION = (
    "Reemplazá el resumen por uno nuevo de no más de 500 caracteres, usando "
    "el perfil actual del hogar como fuente de verdad. "
    "Incluí preferencias, especie, ubicación, datos del hogar, decisiones "
    "relevantes y tareas pendientes. No incluyas datos sensibles ni inventes "
    "información. Si el perfil cambió, descartá conclusiones incompatibles "
    "del resumen anterior."
)
