import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { SendHorizontal, Square } from 'lucide-react';

interface ChatInputProps {
  onSend: (content: string) => void;
  onStop: () => void;
  isStreaming: boolean;
  disabled: boolean;
}

export function ChatInput({
  onSend,
  onStop,
  isStreaming,
  disabled,
}: ChatInputProps) {
  const [value, setValue] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) {
      return;
    }
    textarea.style.height = 'auto';
    textarea.style.height = `${Math.min(textarea.scrollHeight, 168)}px`;
  }, [value]);

  const submit = () => {
    if (disabled || isStreaming) {
      return;
    }
    const content = value.trim();
    if (content.length === 0) {
      return;
    }
    onSend(content);
    setValue('');
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    submit();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <form onSubmit={handleSubmit} className="w-full">
      <div className="flex items-end gap-2 rounded-2xl border border-stone-300 bg-white p-2 shadow-sm transition focus-within:border-emerald-400 focus-within:ring-2 focus-within:ring-emerald-100">
        <textarea
          ref={textareaRef}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={handleKeyDown}
          rows={1}
          placeholder="Escribí tu mensaje…"
          aria-label="Mensaje para el asistente"
          disabled={disabled}
          className="max-h-[168px] min-h-[42px] flex-1 resize-none border-0 bg-transparent px-2 py-2 text-sm leading-relaxed text-stone-800 outline-none placeholder:text-stone-400 disabled:cursor-not-allowed disabled:opacity-60"
        />

        {isStreaming ? (
          <button
            type="button"
            onClick={onStop}
            className="flex h-10 shrink-0 items-center gap-1.5 rounded-xl bg-stone-800 px-3 text-xs font-semibold text-white transition hover:bg-stone-900"
          >
            <Square className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
            Detener
          </button>
        ) : (
          <button
            type="submit"
            disabled={disabled || value.trim().length === 0}
            aria-label="Enviar mensaje"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-stone-200 disabled:text-stone-400"
          >
            <SendHorizontal className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <p className="mt-1.5 px-1 text-[11px] text-stone-400">
        Enter para enviar · Shift+Enter para un salto de línea. Las respuestas
        pueden contener errores: verificá la información antes de adoptar.
      </p>
    </form>
  );
}
