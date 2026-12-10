import { useState } from 'react';
import {
  AlertTriangle,
  Loader2,
  MapPin,
  PawPrint,
  RefreshCw,
  SlidersHorizontal,
} from 'lucide-react';
import { AdopterContextDrawer } from './AdopterContextDrawer';
import { ChatInput } from './ChatInput';
import { ErrorAlert } from './ErrorAlert';
import { MessageList } from './MessageList';
import { describeLocation } from '../utils/format';
import type { GeolocationStatus } from '../hooks/useGeolocation';
import type {
  ActiveToolState,
  AdopterContext,
  ChatErrorState,
  Conversation,
  HouseholdProfile,
  Message,
} from '../types/chat';

const EMPTY_CONTEXT: AdopterContext = { location: null, household: null };

interface ChatLayoutProps {
  conversation: Conversation | null;
  messages: Message[];
  streamingText: string;
  isStreaming: boolean;
  isLoadingConversation: boolean;
  isUpdatingContext: boolean;
  activeTool: ActiveToolState | null;
  error: ChatErrorState | null;
  geoStatus: GeolocationStatus;
  geoError: string | null;
  onSend: (content: string) => void;
  onStop: () => void;
  onRetry: () => void;
  onDismissError: () => void;
  onSaveHousehold: (household: HouseholdProfile) => Promise<void>;
  onShareLocation: (reference: string) => Promise<void>;
  onClearLocation: () => Promise<void>;
}

export function ChatLayout({
  conversation,
  messages,
  streamingText,
  isStreaming,
  isLoadingConversation,
  isUpdatingContext,
  activeTool,
  error,
  geoStatus,
  geoError,
  onSend,
  onStop,
  onRetry,
  onDismissError,
  onSaveHousehold,
  onShareLocation,
  onClearLocation,
}: ChatLayoutProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const context = conversation?.adopter_context ?? EMPTY_CONTEXT;
  const location = context.location;

  const renderDrawer = (onClose?: () => void) => (
    <AdopterContextDrawer
      context={context}
      isSaving={isUpdatingContext}
      isStreaming={isStreaming}
      geoStatus={geoStatus}
      geoError={geoError}
      onSaveHousehold={onSaveHousehold}
      onShareLocation={onShareLocation}
      onClearLocation={onClearLocation}
      onClose={onClose}
    />
  );

  return (
    <div className="flex h-dvh min-h-0 flex-col bg-stone-50">
      <header className="z-20 shrink-0 border-b border-stone-200/80 bg-white/85 backdrop-blur">
        <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-emerald-600 text-white shadow-sm shadow-emerald-600/20">
              <PawPrint className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h1 className="truncate text-base font-semibold tracking-tight text-stone-900">
                Adopta
              </h1>
              <p className="truncate text-xs text-stone-500">
                Asistente de adopción responsable
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              title="Ver contexto del adoptante"
              className="hidden max-w-[15rem] items-center gap-1.5 rounded-full border border-stone-200 bg-white px-3 py-1.5 text-xs text-stone-600 transition hover:border-emerald-200 hover:text-emerald-700 md:flex lg:hidden"
            >
              <MapPin
                className={`h-3.5 w-3.5 shrink-0 ${
                  location ? 'text-emerald-600' : 'text-stone-400'
                }`}
                aria-hidden="true"
              />
              <span className="truncate">{describeLocation(location)}</span>
            </button>

            <div className="hidden items-center gap-1.5 rounded-full border border-stone-200 bg-white px-3 py-1.5 text-xs text-stone-600 lg:flex">
              <MapPin
                className={`h-3.5 w-3.5 shrink-0 ${
                  location ? 'text-emerald-600' : 'text-stone-400'
                }`}
                aria-hidden="true"
              />
              <span className="max-w-[13rem] truncate">
                {describeLocation(location)}
              </span>
            </div>

            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-white px-3 py-2 text-xs font-medium text-stone-600 transition hover:border-emerald-200 hover:text-emerald-700 lg:hidden"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
              Contexto
            </button>
          </div>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <main className="flex min-w-0 flex-1 flex-col">
          <div className="min-h-0 flex-1">
            {isLoadingConversation ? (
              <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-stone-500">
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-100 text-emerald-700">
                  <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
                </div>
                Preparando tu conversación…
              </div>
            ) : conversation ? (
              <MessageList
                messages={messages}
                streamingText={streamingText}
                isStreaming={isStreaming}
                activeTool={activeTool}
                onSuggestion={onSend}
              />
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
                <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-red-50 text-red-600">
                  <AlertTriangle className="h-6 w-6" aria-hidden="true" />
                </div>
                <h2 className="text-lg font-semibold text-stone-900">
                  No pudimos iniciar la conversación
                </h2>
                <p className="max-w-md text-sm text-stone-500">
                  {error?.message ??
                    'Verificá que el backend esté disponible e intentá de nuevo.'}
                </p>
                <button
                  type="button"
                  onClick={onRetry}
                  className="mt-1 inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-emerald-700"
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  Reintentar conexión
                </button>
              </div>
            )}
          </div>

          <div className="shrink-0 border-t border-stone-200 bg-white/90 backdrop-blur">
            <div className="mx-auto w-full max-w-3xl px-4 py-3 sm:px-6">
              {conversation ? (
                <ErrorAlert
                  error={error}
                  onRetry={onRetry}
                  onDismiss={onDismissError}
                />
              ) : null}
              <ChatInput
                onSend={onSend}
                onStop={onStop}
                isStreaming={isStreaming}
                disabled={!conversation || isLoadingConversation}
              />
            </div>
          </div>
        </main>

        <aside className="hidden w-[22rem] shrink-0 border-l border-stone-200 lg:block">
          {renderDrawer()}
        </aside>
      </div>

      {drawerOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label="Cerrar panel de contexto"
            onClick={() => setDrawerOpen(false)}
            className="absolute inset-0 h-full w-full bg-stone-900/40 backdrop-blur-sm"
          />
          <div className="absolute inset-y-0 right-0 w-full max-w-sm animate-fade-in bg-white shadow-2xl">
            {renderDrawer(() => setDrawerOpen(false))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
