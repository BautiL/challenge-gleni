import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError,
  createConversation,
  getConversation,
  loadStoredConversationId,
  storeConversationId,
  updateConversationContext,
} from '../services/apiClient';
import { streamAssistantReply } from '../services/sseClient';
import type {
  ActiveToolState,
  ChatErrorState,
  ContextPatch,
  Conversation,
  Message,
  TokenUsage,
  ToolInvocation,
  ToolInvocationStatus,
} from '../types/chat';

interface CapturedTool {
  toolCallId: string;
  toolName: string;
  arguments: Record<string, unknown>;
  status: ToolInvocationStatus;
  output: Record<string, unknown> | null;
  latencyMs: number | null;
}

export interface ChatStreamApi {
  conversation: Conversation | null;
  messages: Message[];
  streamingText: string;
  isStreaming: boolean;
  isLoadingConversation: boolean;
  isUpdatingContext: boolean;
  activeTool: ActiveToolState | null;
  error: ChatErrorState | null;
  sendMessage: (content: string) => void;
  stopGeneration: () => void;
  retry: () => void;
  dismissError: () => void;
  updateContext: (patch: ContextPatch) => Promise<void>;
}

function nextSequenceNumber(messages: Message[]): number {
  return messages.reduce(
    (highest, message) => Math.max(highest, message.sequence_number),
    0,
  ) + 1;
}

/**
 * A failed turn followed by a retry can leave two consecutive copies of the
 * same user message in the persisted history (the backend always appends the
 * user turn). Collapse that artifact so the transcript stays readable.
 */
function normalizeMessages(messages: Message[]): Message[] {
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

function buildToolInvocations(captured: CapturedTool[]): ToolInvocation[] {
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

function buildAssistantMessage(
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

/**
 * Owns the chat conversation lifecycle: bootstrap, send, stream, cancel and
 * context updates. Components stay stateless with respect to the transport.
 */
export function useChatStream(): ChatStreamApi {
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [streamingText, setStreamingText] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [isLoadingConversation, setIsLoadingConversation] = useState(true);
  const [isUpdatingContext, setIsUpdatingContext] = useState(false);
  const [activeTool, setActiveTool] = useState<ActiveToolState | null>(null);
  const [error, setError] = useState<ChatErrorState | null>(null);

  const conversationRef = useRef<Conversation | null>(null);
  const messagesRef = useRef<Message[]>([]);
  const isStreamingRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const streamingTextRef = useRef('');
  const lastContentRef = useRef<string | null>(null);
  const syncVersionRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(
    () => () => {
      mountedRef.current = false;
      abortRef.current?.abort();
    },
    [],
  );

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  const applyConversation = useCallback((next: Conversation) => {
    const normalized = normalizeMessages(next.messages);
    conversationRef.current = next;
    messagesRef.current = normalized;
    setConversation(next);
    setMessages(normalized);
    storeConversationId(next.id);
  }, []);

  const initialize = useCallback(async () => {
    setIsLoadingConversation(true);
    setError(null);

    try {
      const storedId = loadStoredConversationId();
      if (storedId !== null) {
        try {
          const existing = await getConversation(storedId);
          if (!mountedRef.current) {
            return;
          }
          applyConversation(existing);
          return;
        } catch (storedError) {
          if (
            !(storedError instanceof ApiError) ||
            (storedError.status !== 404 && storedError.status !== 403)
          ) {
            throw storedError;
          }
          storeConversationId(null);
        }
      }

      const created = await createConversation();
      if (!mountedRef.current) {
        return;
      }
      applyConversation(created);
    } catch (initializationError) {
      if (!mountedRef.current) {
        return;
      }
      storeConversationId(null);
      const apiError =
        initializationError instanceof ApiError ? initializationError : null;
      setError({
        code: apiError?.code ?? 'NETWORK_ERROR',
        message:
          apiError?.message ??
          'No se pudo iniciar la conversación. Verificá que el backend esté disponible.',
        recoverable: true,
        retryable: true,
      });
    } finally {
      if (mountedRef.current) {
        setIsLoadingConversation(false);
      }
    }
  }, [applyConversation]);

  useEffect(() => {
    void initialize();
  }, [initialize]);

  /**
   * Re-read the persisted conversation after a terminal event. The local state
   * already shows the answer, so a failure here is intentionally silent.
   */
  const syncConversation = useCallback(async () => {
    const current = conversationRef.current;
    if (!current) {
      return;
    }
    const version = syncVersionRef.current;
    try {
      const fresh = await getConversation(current.id);
      if (
        !mountedRef.current ||
        version !== syncVersionRef.current ||
        isStreamingRef.current
      ) {
        return;
      }
      applyConversation(fresh);
    } catch {
      // Keep the locally assembled messages when the refresh cannot complete.
    }
  }, [applyConversation]);

  const sendMessageInternal = useCallback(
    (rawContent: string, appendUserMessage: boolean) => {
      const content = rawContent.trim();
      const current = conversationRef.current;
      if (!current || isStreamingRef.current || content.length === 0) {
        return;
      }

      syncVersionRef.current += 1;
      lastContentRef.current = content;
      streamingTextRef.current = '';
      setStreamingText('');
      setActiveTool(null);
      setError(null);
      setIsStreaming(true);
      isStreamingRef.current = true;

      if (appendUserMessage) {
        setMessages((previous) => [
          ...previous,
          {
            id: null,
            sequence_number: nextSequenceNumber(previous),
            role: 'USER',
            content,
            tool_call_id: null,
            token_usage: null,
            tool_invocations: [],
            created_at: new Date().toISOString(),
          },
        ]);
      }

      const controller = new AbortController();
      abortRef.current = controller;
      const capturedTools: CapturedTool[] = [];
      let terminal = false;

      const run = async () => {
        try {
          for await (const event of streamAssistantReply(
            current.id,
            { content },
            controller.signal,
          )) {
            if (!mountedRef.current) {
              break;
            }

            switch (event.type) {
              case 'token':
                streamingTextRef.current += event.text;
                setStreamingText(streamingTextRef.current);
                setActiveTool(null);
                break;

              case 'tool_call':
                capturedTools.push({
                  toolCallId: event.tool_call_id,
                  toolName: event.tool_name,
                  arguments: event.arguments,
                  status: 'PENDING',
                  output: null,
                  latencyMs: null,
                });
                setActiveTool({
                  toolCallId: event.tool_call_id,
                  toolName: event.tool_name,
                  arguments: event.arguments,
                  startedAt: Date.now(),
                });
                break;

              case 'tool_result': {
                const captured = capturedTools.find(
                  (tool) => tool.toolCallId === event.tool_call_id,
                );
                if (captured) {
                  captured.status = event.status;
                  captured.output = event.output;
                  captured.latencyMs = event.latency_ms;
                }
                setActiveTool((currentTool) =>
                  currentTool?.toolCallId === event.tool_call_id
                    ? null
                    : currentTool,
                );
                break;
              }

              case 'done': {
                terminal = true;
                const finalText = streamingTextRef.current;
                const invocations = buildToolInvocations(capturedTools);
                const messageId = event.message_id;
                const usage = event.usage;
                setMessages((previous) => [
                  ...previous,
                  buildAssistantMessage(
                    previous,
                    finalText,
                    usage,
                    messageId,
                    invocations,
                  ),
                ]);
                streamingTextRef.current = '';
                setStreamingText('');
                setActiveTool(null);
                break;
              }

              case 'error': {
                terminal = true;
                setError({
                  code: event.code,
                  message: event.message,
                  recoverable: event.recoverable,
                  retryable: true,
                });
                streamingTextRef.current = '';
                setStreamingText('');
                setActiveTool(null);
                break;
              }
            }

            if (terminal) {
              break;
            }
          }

          if (!terminal && !controller.signal.aborted) {
            setError({
              code: 'STREAM_INTERRUPTED',
              message:
                'La conexión se interrumpió antes de completar la respuesta.',
              recoverable: true,
              retryable: true,
            });
            streamingTextRef.current = '';
            setStreamingText('');
            setActiveTool(null);
          }
        } catch (streamError) {
          if (controller.signal.aborted) {
            // Keep the tokens produced before the user pressed "Detener".
            const partial = streamingTextRef.current;
            if (partial.length > 0) {
              const invocations = buildToolInvocations(capturedTools);
              const assistant = buildAssistantMessage(
                [],
                partial,
                null,
                null,
                invocations,
              );
              setMessages((previous) => [
                ...previous,
                { ...assistant, sequence_number: nextSequenceNumber(previous) },
              ]);
            }
            streamingTextRef.current = '';
            setStreamingText('');
            setActiveTool(null);
          } else {
            const apiError =
              streamError instanceof ApiError ? streamError : null;
            setError({
              code: apiError?.code ?? 'NETWORK_ERROR',
              message:
                apiError?.message ??
                (streamError instanceof Error
                  ? streamError.message
                  : 'No se pudo conectar con el servidor.'),
              recoverable: true,
              retryable: true,
            });
            streamingTextRef.current = '';
            setStreamingText('');
            setActiveTool(null);
          }
        } finally {
          if (abortRef.current === controller) {
            abortRef.current = null;
          }
          isStreamingRef.current = false;
          if (mountedRef.current) {
            setIsStreaming(false);
          }
          if (!controller.signal.aborted) {
            void syncConversation();
          }
        }
      };

      void run();
    },
    [syncConversation],
  );

  const sendMessage = useCallback(
    (content: string) => {
      sendMessageInternal(content, true);
    },
    [sendMessageInternal],
  );

  const stopGeneration = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  const retry = useCallback(() => {
    if (isStreamingRef.current) {
      return;
    }
    setError(null);
    if (!conversationRef.current) {
      void initialize();
      return;
    }
    const content = lastContentRef.current;
    if (content !== null) {
      const last = messagesRef.current[messagesRef.current.length - 1];
      const alreadyPersisted =
        last !== undefined &&
        last.role === 'USER' &&
        (last.content ?? '').trim() === content.trim();
      sendMessageInternal(content, !alreadyPersisted);
    }
  }, [initialize, sendMessageInternal]);

  const dismissError = useCallback(() => {
    setError(null);
  }, []);

  const updateContext = useCallback(
    async (patch: ContextPatch) => {
      const current = conversationRef.current;
      if (!current || isStreamingRef.current) {
        return;
      }
      setIsUpdatingContext(true);
      setError(null);
      try {
        const updated = await updateConversationContext(current.id, patch);
        if (mountedRef.current) {
          applyConversation(updated);
        }
      } catch (updateError) {
        if (mountedRef.current) {
          const apiError =
            updateError instanceof ApiError ? updateError : null;
          setError({
            code: apiError?.code ?? 'CONTEXT_UPDATE_FAILED',
            message:
              apiError?.message ??
              'No se pudo actualizar el contexto del adoptante.',
            recoverable: true,
            retryable: false,
          });
        }
        throw updateError;
      } finally {
        if (mountedRef.current) {
          setIsUpdatingContext(false);
        }
      }
    },
    [applyConversation],
  );

  return {
    conversation,
    messages,
    streamingText,
    isStreaming,
    isLoadingConversation,
    isUpdatingContext,
    activeTool,
    error,
    sendMessage,
    stopGeneration,
    retry,
    dismissError,
    updateContext,
  };
}
