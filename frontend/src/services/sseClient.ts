import {
  ApiError,
  apiUrl,
  readApiErrorMessage,
  statusToErrorCode,
  sseRequestHeaders,
} from './apiClient';
import type {
  SendMessagePayload,
  StreamEvent,
  TokenUsage,
  ToolInvocationStatus,
} from '../types/chat';

const TOOL_STATUSES: readonly ToolInvocationStatus[] = [
  'PENDING',
  'APPROVED',
  'REJECTED',
  'EXECUTED',
  'FAILED',
];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isToolStatus(value: unknown): value is ToolInvocationStatus {
  return (
    typeof value === 'string' &&
    (TOOL_STATUSES as readonly string[]).includes(value)
  );
}

function parseUsage(value: unknown): TokenUsage | null {
  if (!isRecord(value)) {
    return null;
  }
  const prompt = value.prompt_tokens;
  const completion = value.completion_tokens;
  const total = value.total_tokens;
  const estimatedCost = value.estimated_cost;
  if (
    typeof prompt !== 'number' ||
    typeof completion !== 'number' ||
    typeof total !== 'number' ||
    typeof estimatedCost !== 'string'
  ) {
    return null;
  }
  return {
    prompt_tokens: prompt,
    completion_tokens: completion,
    total_tokens: total,
    estimated_cost: estimatedCost,
  };
}

/**
 * Translate a single SSE frame into a typed event.
 *
 * Unknown events, comment-only frames and malformed JSON are ignored instead of
 * breaking the stream; the backend contract is authoritative, but a partial or
 * future frame must not take the UI down.
 */
export function parseSseFrame(frame: string): StreamEvent | null {
  let eventName = '';
  const dataLines: string[] = [];

  for (const line of frame.split(/\r?\n/)) {
    if (line.length === 0 || line.startsWith(':')) {
      continue;
    }
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) {
      value = value.slice(1);
    }
    if (field === 'event') {
      eventName = value.trim();
    } else if (field === 'data') {
      dataLines.push(value);
    }
  }

  if (!eventName || dataLines.length === 0) {
    return null;
  }

  const data = dataLines.join('\n');
  if (data === '[DONE]') {
    return null;
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(data);
  } catch {
    return null;
  }
  if (!isRecord(parsed)) {
    return null;
  }

  switch (eventName) {
    case 'token': {
      return typeof parsed.text === 'string'
        ? { type: 'token', text: parsed.text }
        : null;
    }
    case 'tool_call': {
      const toolCallId = parsed.tool_call_id;
      const toolName = parsed.tool_name;
      if (
        typeof toolCallId !== 'string' ||
        typeof toolName !== 'string' ||
        !isRecord(parsed.arguments)
      ) {
        return null;
      }
      return {
        type: 'tool_call',
        tool_call_id: toolCallId,
        tool_name: toolName,
        arguments: parsed.arguments,
      };
    }
    case 'tool_result': {
      const toolCallId = parsed.tool_call_id;
      const toolName = parsed.tool_name;
      const status = parsed.status;
      if (
        typeof toolCallId !== 'string' ||
        typeof toolName !== 'string' ||
        !isToolStatus(status)
      ) {
        return null;
      }
      return {
        type: 'tool_result',
        tool_call_id: toolCallId,
        tool_name: toolName,
        status,
        output: isRecord(parsed.output) ? parsed.output : {},
        latency_ms:
          typeof parsed.latency_ms === 'number' ? parsed.latency_ms : 0,
      };
    }
    case 'done': {
      const conversationId = parsed.conversation_id;
      if (typeof conversationId !== 'number') {
        return null;
      }
      return {
        type: 'done',
        conversation_id: conversationId,
        message_id:
          typeof parsed.message_id === 'number' ? parsed.message_id : null,
        usage: parseUsage(parsed.usage),
      };
    }
    case 'error': {
      const code = parsed.code;
      const message = parsed.message;
      if (typeof code !== 'string' || typeof message !== 'string') {
        return null;
      }
      return {
        type: 'error',
        code,
        message,
        recoverable: parsed.recoverable === true,
      };
    }
    default:
      return null;
  }
}

interface DrainedBuffer {
  frames: string[];
  rest: string;
}

/**
 * Split complete ``\n\n``-delimited frames out of the accumulated buffer.
 *
 * The remainder is returned so the caller can prepend the next chunk: a frame
 * split across TCP packets is only emitted once its terminator arrives.
 */
export function drainFrames(buffer: string): DrainedBuffer {
  const frames: string[] = [];
  const pattern = /\r?\n\r?\n/g;
  let start = 0;
  let match = pattern.exec(buffer);

  while (match !== null) {
    frames.push(buffer.slice(start, match.index));
    start = match.index + match[0].length;
    match = pattern.exec(buffer);
  }

  return { frames, rest: buffer.slice(start) };
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === 'AbortError';
}

/**
 * Open the SSE chat stream and yield typed events as they arrive.
 *
 * Uses ``fetch`` (not ``EventSource``) so the POST body and the ``X-User-Id``
 * header can be sent. Cancellation is delegated to the supplied
 * ``AbortSignal``, which aborts the underlying request and the reader.
 */
export async function* streamAssistantReply(
  conversationId: number,
  payload: SendMessagePayload,
  signal: AbortSignal,
): AsyncGenerator<StreamEvent, void, void> {
  let response: Response;
  try {
    response = await fetch(
      apiUrl(`/api/v1/conversations/${conversationId}/messages`),
      {
        method: 'POST',
        headers: sseRequestHeaders(),
        body: JSON.stringify(payload),
        signal,
      },
    );
  } catch (error) {
    if (isAbortError(error) || signal.aborted) {
      throw error;
    }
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

  if (!response.body) {
    throw new ApiError(
      'El servidor no devolvió un stream legible.',
      502,
      'EMPTY_STREAM',
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const drained = drainFrames(buffer);
      buffer = drained.rest;
      for (const frame of drained.frames) {
        const event = parseSseFrame(frame);
        if (event) {
          yield event;
        }
      }
    }

    buffer += decoder.decode();
    if (buffer.trim().length > 0) {
      const event = parseSseFrame(buffer);
      if (event) {
        yield event;
      }
    }
  } finally {
    reader.releaseLock();
  }
}
