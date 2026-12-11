import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from 'react';
import {
  ApiError,
  createConversation,
  getConversation,
  loadStoredConversationId,
  storeConversationId,
  updateConversationContext,
} from '../services/apiClient';
import type {
  ChatErrorState,
  ContextPatch,
  Conversation,
  Message,
} from '../types/chat';
import { normalizeMessages } from './chatStreamHelpers';

interface ConversationSessionApi {
  conversation: Conversation | null;
  messages: Message[];
  isLoadingConversation: boolean;
  isUpdatingContext: boolean;
  error: ChatErrorState | null;
  conversationRef: MutableRefObject<Conversation | null>;
  messagesRef: MutableRefObject<Message[]>;
  mountedRef: MutableRefObject<boolean>;
  setError: (error: ChatErrorState | null) => void;
  setMessages: Dispatch<SetStateAction<Message[]>>;
  incrementSyncVersion: () => number;
  applyConversation: (conversation: Conversation) => void;
  initialize: () => Promise<void>;
  syncConversation: () => Promise<void>;
  updateContext: (patch: ContextPatch) => Promise<void>;
}

export function useConversationSession(
  isStreamingRef: MutableRefObject<boolean>,
): ConversationSessionApi {
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoadingConversation, setIsLoadingConversation] = useState(true);
  const [isUpdatingContext, setIsUpdatingContext] = useState(false);
  const [error, setError] = useState<ChatErrorState | null>(null);

  const conversationRef = useRef<Conversation | null>(null);
  const messagesRef = useRef<Message[]>([]);
  const syncVersionRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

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
      // Keep locally assembled messages when the refresh cannot complete.
    }
  }, [applyConversation, isStreamingRef]);

  const incrementSyncVersion = useCallback(() => {
    syncVersionRef.current += 1;
    return syncVersionRef.current;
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
    [applyConversation, isStreamingRef],
  );

  return {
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
    applyConversation,
    initialize,
    syncConversation,
    updateContext,
  };
}
