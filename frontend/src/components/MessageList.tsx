import { useEffect, useRef, useState } from 'react';
import { ArrowDown, Bot, PawPrint, Sparkles } from 'lucide-react';
import { MarkdownMessage } from './MarkdownMessage';
import { MessageBubble } from './MessageBubble';
import { ToolExecutionIndicator } from './ToolExecutionIndicator';
import type { ActiveToolState, Message } from '../types/chat';

const SUGGESTIONS: ReadonlyArray<string> = [
  'Quiero adoptar un perro y vivo en un departamento chico.',
  '¿Qué cuidados necesita un gato adoptado?',
  'Mostrame centros de adopción cerca de mi ubicación.',
];

function TypingDots() {
  return (
    <div className="flex items-center gap-1 py-1" aria-label="El asistente está escribiendo">
      {[0, 1, 2].map((index) => (
        <span
          key={index}
          className="h-1.5 w-1.5 animate-bounce rounded-full bg-stone-400"
          style={{ animationDelay: `${index * 140}ms` }}
        />
      ))}
    </div>
  );
}

interface StreamingBubbleProps {
  text: string;
  isStreaming: boolean;
  activeTool: ActiveToolState | null;
}

function StreamingBubble({ text, isStreaming, activeTool }: StreamingBubbleProps) {
  return (
    <div className="flex animate-fade-in gap-3">
      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-emerald-700">
        <Bot className="h-4 w-4" aria-hidden="true" />
      </div>
      <div className="min-w-0 max-w-[88%] rounded-2xl rounded-tl-md border border-stone-200 bg-white px-4 py-3 shadow-sm">
        {activeTool ? <ToolExecutionIndicator tool={activeTool} /> : null}
        {text.length > 0 ? (
          <div>
            <MarkdownMessage content={text} />
            {isStreaming ? (
              <span
                className="ml-0.5 inline-block h-3.5 w-0.5 animate-pulse-soft rounded-full bg-emerald-600 align-middle"
                aria-hidden="true"
              />
            ) : null}
          </div>
        ) : activeTool ? null : isStreaming ? (
          <TypingDots />
        ) : null}
      </div>
    </div>
  );
}

function EmptyState({ onSuggestion }: { onSuggestion: (text: string) => void }) {
  return (
    <div className="flex h-full flex-col items-center justify-center overflow-y-auto px-6 py-12 text-center">
      <div className="flex h-16 w-16 items-center justify-center rounded-3xl bg-emerald-600 text-white shadow-lg shadow-emerald-600/20">
        <PawPrint className="h-8 w-8" aria-hidden="true" />
      </div>
      <h2 className="mt-5 text-xl font-semibold tracking-tight text-stone-900">
        Encontrá a tu compañero ideal
      </h2>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-stone-500">
        Contame cómo es tu hogar y qué estás buscando. Puedo recomendarte
        centros de adopción cercanos, cuentas verificadas y guías de cuidado.
      </p>

      <div className="mt-7 grid w-full max-w-xl gap-2 sm:grid-cols-3">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion}
            type="button"
            onClick={() => onSuggestion(suggestion)}
            className="group flex items-start gap-2 rounded-xl border border-stone-200 bg-white px-3 py-3 text-left text-xs leading-snug text-stone-600 shadow-sm transition hover:-translate-y-0.5 hover:border-emerald-300 hover:text-emerald-800 hover:shadow-md"
          >
            <Sparkles
              className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500"
              aria-hidden="true"
            />
            {suggestion}
          </button>
        ))}
      </div>

      <p className="mt-8 text-[11px] uppercase tracking-wide text-stone-400">
        Adopción responsable · Respuestas generadas por IA
      </p>
    </div>
  );
}

function messageKey(message: Message): string {
  return `${message.id ?? 'local'}-${message.sequence_number}-${message.role}`;
}

interface MessageListProps {
  messages: Message[];
  streamingText: string;
  isStreaming: boolean;
  activeTool: ActiveToolState | null;
  onSuggestion: (text: string) => void;
}

export function MessageList({
  messages,
  streamingText,
  isStreaming,
  activeTool,
  onSuggestion,
}: MessageListProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottomRef = useRef(true);
  const previousCountRef = useRef(messages.length);
  const [showJump, setShowJump] = useState(false);

  const scrollToBottom = (behavior: ScrollBehavior) => {
    const container = scrollRef.current;
    if (!container) {
      return;
    }
    container.scrollTo({ top: container.scrollHeight, behavior });
  };

  const handleScroll = () => {
    const container = scrollRef.current;
    if (!container) {
      return;
    }
    const distance =
      container.scrollHeight - container.scrollTop - container.clientHeight;
    const nearBottom = distance < 140;
    stickToBottomRef.current = nearBottom;
    setShowJump(!nearBottom && (isStreaming || messages.length > 0));
  };

  useEffect(() => {
    const container = scrollRef.current;
    if (container) {
      container.scrollTop = container.scrollHeight;
    }
  }, []);

  useEffect(() => {
    if (messages.length > previousCountRef.current) {
      stickToBottomRef.current = true;
      setShowJump(false);
      scrollToBottom('smooth');
    }
    previousCountRef.current = messages.length;
  }, [messages.length]);

  useEffect(() => {
    if (stickToBottomRef.current) {
      scrollToBottom('auto');
    }
  }, [streamingText, activeTool, isStreaming]);

  if (messages.length === 0 && !isStreaming && streamingText.length === 0) {
    return <EmptyState onSuggestion={onSuggestion} />;
  }

  return (
    <div className="relative h-full">
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="h-full overflow-y-auto px-4 py-6 sm:px-6"
      >
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-5">
          {messages.map((message) => (
            <MessageBubble key={messageKey(message)} message={message} />
          ))}

          {isStreaming || streamingText.length > 0 ? (
            <StreamingBubble
              text={streamingText}
              isStreaming={isStreaming}
              activeTool={activeTool}
            />
          ) : null}

          <div aria-hidden="true" className="h-1" />
        </div>
      </div>

      {showJump ? (
        <button
          type="button"
          onClick={() => {
            stickToBottomRef.current = true;
            setShowJump(false);
            scrollToBottom('smooth');
          }}
          className="absolute bottom-4 left-1/2 flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-stone-200 bg-white px-3 py-1.5 text-xs font-medium text-stone-600 shadow-lg transition hover:text-emerald-700"
        >
          <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
          Ir al final
        </button>
      ) : null}
    </div>
  );
}
