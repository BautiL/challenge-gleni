import {
  AGENT_PROFILE_NAME,
  API_BASE_URL,
  CONVERSATION_STORAGE_KEY,
  USER_ID,
} from '../config';
import type {
  ContextPatch,
  Conversation,
  CreateConversationInput,
} from '../types/chat';

/**
 * Error raised by the REST client and by the SSE handshake.
 *
 * ``status`` is 0 for transport failures (backend unreachable, DNS, CORS...).
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(message: string, status: number, code = 'API_ERROR') {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

export function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export function authHeaders(): Record<string, string> {
  return { 'X-User-Id': String(USER_ID) };
}

export function sseRequestHeaders(): Record<string, string> {
  return {
    Accept: 'text/event-stream',
    'Content-Type': 'application/json',
    ...authHeaders(),
  };
}

export function statusToErrorCode(status: number): string {
  switch (status) {
    case 401:
      return 'UNAUTHORIZED';
    case 403:
      return 'ACCESS_DENIED';
    case 404:
      return 'NOT_FOUND';
    case 422:
      return 'VALIDATION_ERROR';
    case 503:
      return 'SERVICE_UNAVAILABLE';
    default:
      return 'API_ERROR';
  }
}

interface FastApiIssue {
  msg?: unknown;
}

function extractDetail(payload: unknown): string | null {
  if (typeof payload === 'string') {
    return payload.trim().length > 0 ? payload : null;
  }
  if (typeof payload !== 'object' || payload === null) {
    return null;
  }

  const detail = (payload as { detail?: unknown }).detail;
  if (typeof detail === 'string') {
    return detail;
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((issue) => {
        if (typeof issue !== 'object' || issue === null) {
          return null;
        }
        const msg = (issue as FastApiIssue).msg;
        return typeof msg === 'string' ? msg : null;
      })
      .filter((msg): msg is string => msg !== null);
    return messages.length > 0 ? messages.join(' ') : null;
  }
  return null;
}

export async function readApiErrorMessage(response: Response): Promise<string> {
  const fallback = `La solicitud falló (${response.status}).`;
  try {
    const text = await response.text();
    if (!text) {
      return fallback;
    }
    try {
      const parsed: unknown = JSON.parse(text);
      return extractDetail(parsed) ?? fallback;
    } catch {
      return text.length > 300 ? `${text.slice(0, 300)}…` : text;
    }
  } catch {
    return fallback;
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH';
  body?: unknown;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...authHeaders(),
  };
  const init: RequestInit = {
    method: options.method ?? 'GET',
    headers,
  };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(apiUrl(path), init);
  } catch {
    throw new ApiError(
      'No se pudo conectar con el servidor. Verificá que el backend esté en ejecución.',
      0,
      'NETWORK_ERROR',
    );
  }

  if (!response.ok) {
    const message = await readApiErrorMessage(response);
    throw new ApiError(message, response.status, statusToErrorCode(response.status));
  }

  return (await response.json()) as T;
}

export function createConversation(
  input: CreateConversationInput = {},
): Promise<Conversation> {
  const body: CreateConversationInput = {
    agent_profile_name: input.agent_profile_name ?? AGENT_PROFILE_NAME,
  };
  if (input.location) {
    body.location = input.location;
  }
  if (input.household) {
    body.household = input.household;
  }
  return request<Conversation>('/api/v1/conversations', {
    method: 'POST',
    body,
  });
}

export function getConversation(conversationId: number): Promise<Conversation> {
  return request<Conversation>(`/api/v1/conversations/${conversationId}`);
}

export function updateConversationContext(
  conversationId: number,
  patch: ContextPatch,
): Promise<Conversation> {
  return request<Conversation>(`/api/v1/conversations/${conversationId}/context`, {
    method: 'PATCH',
    body: patch,
  });
}

export function loadStoredConversationId(): number | null {
  try {
    const raw = window.localStorage.getItem(CONVERSATION_STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const value = Number.parseInt(raw, 10);
    return Number.isFinite(value) && value > 0 ? value : null;
  } catch {
    return null;
  }
}

export function storeConversationId(conversationId: number | null): void {
  try {
    if (conversationId === null) {
      window.localStorage.removeItem(CONVERSATION_STORAGE_KEY);
    } else {
      window.localStorage.setItem(CONVERSATION_STORAGE_KEY, String(conversationId));
    }
  } catch {
    // Storage can be unavailable (private mode / blocked cookies); the chat
    // still works, it just will not remember the conversation after a reload.
  }
}
