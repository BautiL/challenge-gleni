# Frontend · Asistente de adopción

React + TypeScript + Vite + Tailwind CSS para el chatbot de adopción de
mascotas. Consume la API FastAPI del directorio `backend/`.

## Requisitos

- Node.js 20.19+ (recomendado 22)
- Backend en ejecución (`http://127.0.0.1:8000` por defecto)
- Perfil `adoption-agent` creado en la base de datos

## Puesta en marcha

```bash
npm install
npm run dev
```

La aplicación queda en `http://localhost:5173`.

## Configuración

Copiá `.env.example` a `.env` y ajustá los valores:

| Variable | Default | Descripción |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | URL del backend (sin `/` final) |
| `VITE_USER_ID` | `1` | Valor del header `X-User-Id` |
| `VITE_AGENT_PROFILE_NAME` | `adoption-agent` | Perfil usado al crear la conversación |

El backend permite CORS desde `http://localhost:5173` y
`http://127.0.0.1:5173`.

## Scripts

```bash
npm run dev        # servidor de desarrollo
npm run typecheck  # chequeo estricto de TypeScript
npm run build      # typecheck + build de producción
npm run preview    # sirve el build
```

## Estructura

```text
src/
├── components/   # ChatLayout, MessageList, MessageBubble, ChatInput, drawer...
├── hooks/        # stream, sesión de conversación y geolocalización
├── services/     # apiClient (REST) y sseClient (fetch + ReadableStream)
├── types/        # contratos alineados con los DTOs del backend
├── utils/        # etiquetas y formato
├── App.tsx
└── main.tsx
```

## Contrato consumido

- `POST /api/v1/conversations`
- `GET /api/v1/conversations/{id}`
- `PATCH /api/v1/conversations/{id}/context`
- `POST /api/v1/conversations/{id}/messages` (SSE)

Eventos SSE soportados: `token`, `tool_call`, `tool_result`, `done`, `error`.
La conversación se recuerda en `localStorage`; si deja de existir, se crea una
nueva automáticamente.
