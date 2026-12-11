import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../services/apiClient';
import { streamAssistantReply } from '../services/sseClient';
import type {
  ActiveToolState,
  ChatErrorState,
  ContextPatch,
  Conversation,
  Message,
} from '../types/chat';
import {
  buildAssistantMessage,
  buildToolInvocations,
  nextSequenceNumber,
  type CapturedTool,
} from './chatStreamHelpers';
import { useConversationSession } from './useConversationSession';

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

export function useChatStream(): ChatStreamApi {
  const [streamingText, setStreamingText] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [activeTool, setActiveTool] = useState<ActiveToolState | null>(null);

  const isStreamingRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const streamingTextRef = useRef('');
  const lastContentRef = useRef<string | null>(null);

  const session = useConversationSession(isStreamingRef);
  const {
    conversation,
    messages,
    isLoadingConversation,
    isUpdatingContext,
    error,
    conversationRef,
    messagesRef,
    mountedRef,
    setError,
    setMessages,
    incrementSyncVersion,
    initialize,
    syncConversation,
    updateContext,
  } = session;

  useEffect(
    () => () => {
      abortRef.current?.abort();
    },
    [],
  );

  const sendMessageInternal = useCallback(
    (rawContent: string, appendUserMessage: boolean) => {
      const content = rawContent.trim();
      const current = conversationRef.current;
      if (!current || isStreamingRef.current || content.length === 0) {
        return;
      }

      incrementSyncVersion();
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
                setMessages((previous) => [
                  ...previous,
                  buildAssistantMessage(
                    previous,
                    finalText,
                    event.usage,
                    event.message_id,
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
    [
      conversationRef,
      incrementSyncVersion,
      mountedRef,
      setError,
      setMessages,
      syncConversation,
    ],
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
  }, [
    conversationRef,
    initialize,
    messagesRef,
    sendMessageInternal,
    setError,
  ]);

  const dismissError = useCallback(() => {
    setError(null);
  }, [setError]);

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
