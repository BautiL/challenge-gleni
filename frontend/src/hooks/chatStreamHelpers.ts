import type {
  Message,
  TokenUsage,
  ToolInvocation,
  ToolInvocationStatus,
} from '../types/chat';

export interface CapturedTool {
  toolCallId: string;
  toolName: string;
  arguments: Record<string, unknown>;
  status: ToolInvocationStatus;
  output: Record<string, unknown> | null;
  latencyMs: number | null;
}

export function nextSequenceNumber(messages: Message[]): number {
  return messages.reduce(
    (highest, message) => Math.max(highest, message.sequence_number),
    0,
  ) + 1;
}

export function normalizeMessages(messages: Message[]): Message[] {
  const normalized: Message[] = [];
  for (const message of messages) {
    const previous = normalized[normalized.length - 1];
    if (
      previous &&
      previous.role === 'USER' &&
      message.role === 'USER' &&
      (previous.content ?? '').trim() === (message.content ?? '').trim()
    ) {
      normalized[normalized.length - 1] = message;
      continue;
    }
    normalized.push(message);
  }
  return normalized;
}

export function buildToolInvocations(
  captured: CapturedTool[],
): ToolInvocation[] {
  return captured.map((tool) => ({
    id: null,
    tool_call_id: tool.toolCallId,
    tool_name: tool.toolName,
    arguments: tool.arguments,
    status: tool.status,
    output: tool.output,
    latency_ms: tool.latencyMs,
  }));
}

export function buildAssistantMessage(
  previous: Message[],
  content: string,
  usage: TokenUsage | null,
  messageId: number | null,
  invocations: ToolInvocation[],
): Message {
  return {
    id: messageId,
    sequence_number: nextSequenceNumber(previous),
    role: 'ASSISTANT',
    content: content.length > 0 ? content : null,
    tool_call_id: null,
    token_usage: usage,
    tool_invocations: invocations,
    created_at: new Date().toISOString(),
  };
}
