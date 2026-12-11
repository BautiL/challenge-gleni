## Sobre el Proyecto

Asistente conversacional impulsado por IA orientado al **cuidado integral de mascotas y la adopción responsable**, diseñado bajo una arquitectura hexagonal con *tool calling* nativo e integraciones deterministas en tiempo real.

### Problema que resuelve
* **Dispersión de recursos para el bienestar y la tenencia responsable:** Tanto quienes ya conviven con una mascota como quienes planean incorporar una enfrentan un ecosistema fragmentado: consejos genéricos o contradictorios sobre nutrición y cuidados diarios, dificultad para ubicar clínicas veterinarias cercanas y canales de adopción en redes sociales dispersos o poco verificables.
* **Falta de orientación adaptada al contexto real del hogar:** Los buscadores tradicionales y chatbots genéricos entregan respuestas estándar sin cruzar las condiciones reales de cada familia (tipo de vivienda, horas que el animal pasa solo, convivencia con niños u otras mascotas) con recursos verificados y geolocalizados.

### Público objetivo
* **Tutores actuales de mascotas:** Personas que ya tienen animales de compañía y buscan una guía accesible y confiable sobre alimentación saludable, rutinas de ejercicio, enriquecimiento ambiental, comportamiento y acceso rápido a veterinarias en su zona.
* **Potenciales adoptantes y tutores primerizos:** Usuarios que desean sumar una mascota a su hogar y necesitan evaluar qué especie o raza se adapta mejor a su espacio y estilo de vida antes de contactar cuentas verificadas de adopción.
* **Rescatistas y refugios con presencia en redes (beneficiarios indirectos):** Cuentas verificadas de Instagram, Facebook o TikTok que difunden animales en adopción y reciben contacto de personas previamente asesoradas sobre el cuidado responsable.

### Propuesta de valor
* **Acompañamiento integral para el cuidado animal en un solo lugar:** Reúne en una única experiencia conversacional la gestión del bienestar diario (dieta, actividades, prevención y convivencia), la búsqueda geolocalizada de veterinarias mediante Google Maps y el acceso a redes sociales verificadas de adopción.
* **Recomendaciones personalizadas con memoria de contexto:** Persiste el perfil del hogar, la rutina y la ubicación del usuario a lo largo de la sesión para ajustar cada pauta de cuidado, alimentación o compatibilidad de especie a su situación concreta.
* **Datos verificados y accionables en tiempo real:** En lugar de depender únicamente de la memoria paramétrica del modelo (evitando alucinaciones de direcciones o enlaces rotos), integra herramientas deterministas que devuelven veterinarias reales con su ubicación exacta, cuentas de adopción curadas y activas desde base de datos, y guías de cuidado respaldadas.

## User Stories

### US-01: Búsqueda de veterinarias cercanas
**Como** tutor o adoptante de una mascota
**Quiero** consultar al asistente por las clínicas veterinarias más cercanas a mi ubicación
**Para** acudir rápidamente ante un control preventivo, vacunación o urgencia médica.

**Criterios de aceptación:**
- [ ] El usuario puede compartir su ubicación mediante la geolocalización del navegador o ingresando su zona en la conversación.
- [ ] El bot invoca de forma nativa la herramienta conectada a Google Maps Places API inyectando las coordenadas de la sesión.
- [ ] La respuesta muestra al menos el nombre, la dirección, la distancia aproximada, el estado de apertura (si está disponible) y un enlace directo a Google Maps.
- [ ] Si el usuario aún no compartió su ubicación, el asistente solicita el permiso antes de intentar la búsqueda sin inventar direcciones.
- [ ] Si la API externa de Google Maps falla o excede el tiempo de espera, el asistente informa la indisponibilidad de manera clara sin interrumpir el chat.

---

### US-02: Recomendación de cuentas verificadas de adopción en redes sociales
**Como** potencial adoptante responsable
**Quiero** pedirle al asistente cuentas de redes sociales que publiquen animales en adopción según la especie o mi zona
**Para** contactar directamente con refugios y rescatistas confiables sin caer en perfiles falsos o inactivos.

**Criterios de aceptación:**
- [ ] El bot consulta exclusivamente la base de datos de cuentas verificadas y activas filtrando por especie y/o zona geográfica.
- [ ] Cada resultado incluye plataforma (Instagram, Facebook o TikTok), nombre del perfil, `@usuario` y enlace clicable directo al perfil.
- [ ] El asistente nunca inventa enlaces ni cuentas provenientes de su memoria paramétrica cuando no hay coincidencias en la base de datos.
- [ ] Si no existen cuentas registradas para la zona o especie solicitada, el bot lo comunica explícitamente y ofrece ampliar el criterio de búsqueda.

---

### US-03: Asesoramiento personalizado sobre cuidado animal y compatibilidad
**Como** tutor actual o futuro adoptante
**Quiero** hacer preguntas sobre alimentación saludable, actividades diarias, comportamiento o especies/razas ideales para mi hogar
**Para** brindar una tenencia responsable y asegurar el bienestar físico y mental del animal.

**Criterios de aceptación:**
- [ ] El asistente consulta las guías estructuradas de cuidado animal respaldando sus recomendaciones sobre nutrición, enriquecimiento ambiental y convivencia.
- [ ] Si el usuario tiene cargado su perfil del hogar, el bot adapta las recomendaciones de raza, especie o rutina según el tipo de vivienda y las horas que el animal pasa solo.
- [ ] Las respuestas se presentan de forma clara y estructurada (listas, viñetas y advertencias relevantes) mediante formato Markdown.
- [ ] Ante consultas de síntomas médicos graves o emergencias, el asistente aclara que no reemplaza el diagnóstico profesional y sugiere acudir a una veterinaria.

---

### US-04: Configuración y persistencia del perfil del hogar y ubicación
**Como** usuario recurrente del asistente
**Quiero** guardar las características de mi vivienda (departamento o casa con patio, presencia de niños u otras mascotas, horas fuera de casa) y mi ubicación
**Para** no tener que repetir mi contexto en cada turno de la conversación y recibir respuestas personalizadas automáticamente.

**Criterios de aceptación:**
- [ ] El usuario dispone de un panel en la interfaz para cargar y actualizar su perfil del hogar y su ubicación GPS.
- [ ] Los datos se persisten asociados a la conversación activa en la base de datos.
- [ ] En los turnos siguientes, el asistente utiliza automáticamente el perfil guardado para personalizar sus recomendaciones y búsquedas.

---

### US-05: Interacción conversacional fluida en tiempo real (Streaming)
**Como** usuario del chatbot
**Quiero** ver cómo se genera la respuesta palabra por palabra y saber cuándo el asistente está consultando servicios externos
**Para** tener una experiencia ágil, transparente y sin esperas silenciosas.

**Criterios de aceptación:**
- [ ] Las respuestas del asistente se renderizan progresivamente en pantalla a medida que llegan los tokens vía Server-Sent Events (SSE).
- [ ] Mientras se ejecuta una herramienta externa (Google Maps, búsqueda de cuentas o guías de cuidado), la interfaz muestra un indicador visual del proceso en curso.
- [ ] El usuario puede detener la generación de una respuesta en curso mediante un botón de cancelación.
- [ ] El historial completo de la conversación se recupera al recargar la página o volver a abrir la sesión.

## ¿Por qué se eligieron esas tools/APIs?

- **OpenAI + LangChain:** permite *tool calling*, streaming y respuestas estructuradas mediante schemas estrictos.
- **Google Places + Geocoding:** busca veterinarias cercanas y convierte coordenadas en barrio o ciudad.
- **Tavily + PostgreSQL:** obtiene información pública cuando no existe contenido local y persiste conversaciones, guías y cuentas curadas.

## ¿Cómo se manejan errores y edge cases?

- Los proveedores externos generan errores específicos y se traducen a respuestas HTTP o eventos SSE.
- Las herramientas validan parámetros, límites, ubicación y configuración antes de ejecutarse.
- Se aplican reintentos ante errores 429, rollback de transacciones y límites de iteraciones.
- El frontend maneja errores de geolocalización, interrupciones de red, abortos y reintentos.

## ¿Qué estrategia se usa para estructurar prompts?

- Prompt base del agente con instrucciones y ejemplos *few-shot*.
- Contexto dinámico de ubicación, hogar y resumen de conversación.
- Historial limitado a 20 mensajes sin romper llamadas a herramientas.
- Respuesta final validada con JSON Schema y citas verificadas contra fuentes reales.

## Limitaciones conocidas

- La autenticación todavía usa `X-User-Id` y no cuenta con login real.
- Las cuentas encontradas mediante Tavily no tienen verificación independiente.
- El sistema depende de la disponibilidad y límites de APIs externas.
- No realiza diagnósticos veterinarios ni reemplaza consultas profesionales.

## Mejoras futuras planeadas

- Implementar autenticación OAuth/JWT y roles.
- Añadir observabilidad, métricas y evaluación automática de respuestas.
- Incorporar caché, verificación de fuentes y herramientas adicionales.
- Mejorar soporte para imágenes, turnos veterinarios y seguimiento post-adopción.

## Screenshots

![Contexto de usuario](screenshots/ss1.png)
![Chat con Bot](screenshots/ss2.png)

## Features bonus
- Persistencia completa con PostgreSQL/Supabase: conversaciones, mensajes, tool calls, perfiles y conocimiento.
- Contexto dinámico del adoptante: ubicación, hogar, cantidad de horas sola, niños y otras mascotas.
- Geolocalización del navegador.

# Guía de Instalación y Ejecución Local

## Requisitos previos

* Python **3.12 o superior**
* [uv](https://docs.astral.sh/uv/getting-started/installation/)
* Node.js **20.19 o superior**
* npm
* PostgreSQL o una base Supabase

## 1. Clonar el proyecto

```powershell
git clone https://github.com/BautiL/challenge-gleni.git
cd challenge-gleni
```

## 2. Configurar el backend

Entrar al directorio:

```powershell
cd backend\app
```

Crear el archivo `.env`:

```powershell
Copy-Item .env.example .env
```

Editar `.env` y completar al menos:

```env
SUPABASE_DB_URL=postgresql://usuario:password@host:puerto/base
OPENAI_API_KEY=sk-...
GOOGLE_MAPS_API_KEY=...
TAVILY_API_KEY=...
ENVIRONMENT=local
DEFAULT_USER_ID=1
DEFAULT_AGENT_PROFILE_NAME=adoption-agent
EXTERNAL_API_MAX_RETRIES=2
```

> **Nota:** La API de Google Maps se usa para veterinarias y geocoding. Tavily se usa para búsquedas públicas. OpenAI es obligatoria para operar el chatbot.

## 3. Instalar dependencias del backend

Desde la raíz del proyecto:

```powershell
uv sync --project backend\app
```

## 4. Crear tablas y perfil inicial

Desde la raíz:

```powershell
uv run --project backend\app python backend\app\init_db.py
```

Este comando:

* Crea las tablas en la base de datos.
* Crea el perfil `adoption-agent`.
* Puede ejecutarse varias veces sin duplicar datos.

## 5. Iniciar el backend

Desde la raíz:

```powershell
uv run --project backend\app fastapi dev backend\app\main.py --host 127.0.0.1 --port 8000
```

Verificar el estado del servicio en:

```text
http://127.0.0.1:8000/health
```

La documentación interactiva de Swagger estará disponible en:

```text
http://127.0.0.1:8000/docs
```

## 6. Configurar el frontend

Abrir otra terminal:

```powershell
cd frontend
Copy-Item .env.example .env
npm install
```

El `.env` puede quedar configurado de la siguiente manera:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_USER_ID=1
VITE_AGENT_PROFILE_NAME=adoption-agent
```

## 7. Iniciar el frontend

```powershell
npm run dev
```

Abrir en el navegador:

```text
http://localhost:5173
```

## 8. Comandos útiles

**Backend (tests):**

```powershell
uv run --project backend\app python -m unittest discover -s backend\tests
```

**Frontend (verificación de tipos y build):**

```powershell
cd frontend
npm run typecheck
npm run build
```

## Consideración para PostgreSQL local

Si usás PostgreSQL local, el valor de conexión puede ser:

```env
SUPABASE_DB_URL=postgresql://postgres:postgres@localhost:5432/postgres
```

El proyecto convierte automáticamente la URL a `postgresql+asyncpg://`.
