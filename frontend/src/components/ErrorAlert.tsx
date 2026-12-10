import { AlertTriangle, RefreshCw, X } from 'lucide-react';
import type { ChatErrorState } from '../types/chat';

interface ErrorAlertProps {
  error: ChatErrorState | null;
  onRetry: () => void;
  onDismiss: () => void;
}

export function ErrorAlert({ error, onRetry, onDismiss }: ErrorAlertProps) {
  if (!error) {
    return null;
  }

  const title =
    error.retryable
      ? 'No pudimos completar la respuesta'
      : 'No se pudo guardar el contexto';

  return (
    <div
      role="alert"
      className="mb-3 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-800"
    >
      <AlertTriangle
        className="mt-0.5 h-4 w-4 shrink-0"
        aria-hidden="true"
      />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{title}</p>
        <p className="mt-0.5 break-words text-red-700">{error.message}</p>
        <p className="mt-1 text-[10px] font-semibold uppercase tracking-wider text-red-400">
          {error.code}
        </p>
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {error.retryable ? (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1 rounded-lg bg-white px-2 py-1 text-xs font-semibold text-red-700 shadow-sm ring-1 ring-red-200 transition hover:bg-red-100"
          >
            <RefreshCw className="h-3 w-3" aria-hidden="true" />
            Reintentar
          </button>
        ) : null}
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Cerrar alerta"
          className="rounded-lg p-1 text-red-400 transition hover:bg-red-100 hover:text-red-700"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
