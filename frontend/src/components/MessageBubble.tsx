import { memo } from 'react';
import { Bot } from 'lucide-react';
import { MarkdownMessage } from './MarkdownMessage';
import { ToolStatusIcon } from './ToolExecutionIndicator';
import { formatNumber, formatTime } from '../utils/format';
import { toolLabel, TOOL_STATUS_LABELS } from '../utils/tools';
import type { Message } from '../types/chat';

function statusClasses(status: Message['tool_invocations'][number]['status']): string {
  if (status === 'FAILED' || status === 'REJECTED') {
    return 'border-red-200 bg-red-50 text-red-700';
  }
  if (status === 'EXECUTED' || status === 'APPROVED') {
    return 'border-emerald-200 bg-emerald-50 text-emerald-700';
  }
  return 'border-stone-200 bg-stone-50 text-stone-600';
}

interface MessageBubbleProps {
  message: Message;
}

/**
 * Rendered inside a memoized list: old messages keep identity and skip the
 * markdown render while the streaming message updates on every token.
 */
export const MessageBubble = memo(function MessageBubble({
  message,
}: MessageBubbleProps) {
  if (message.role === 'SYSTEM' || message.role === 'TOOL') {
    return null;
  }

  if (message.role === 'USER') {
    return (
      <div className="flex animate-fade-in justify-end">
        <div className="flex max-w-[88%] flex-col items-end gap-1">
          <div className="rounded-2xl rounded-br-md bg-emerald-600 px-4 py-2.5 text-sm leading-relaxed text-white shadow-sm">
            <p className="whitespace-pre-wrap break-words">
              {message.content ?? ''}
            </p>
          </div>
          <span className="pr-1 text-[11px] text-stone-400">
            {formatTime(message.created_at)}
          </span>
        </div>
      </div>
    );
  }

  const content = message.content ?? '';
  const hasToolInvocations = message.tool_invocations.length > 0;
  if (content.length === 0 && !hasToolInvocations) {
    return null;
  }

  return (
    <div className="flex animate-fade-in gap-3">
      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-emerald-700">
        <Bot className="h-4 w-4" aria-hidden="true" />
      </div>
      <div className="min-w-0 max-w-[88%] rounded-2xl rounded-tl-md border border-stone-200 bg-white px-4 py-3 shadow-sm">
        {content.length > 0 ? <MarkdownMessage content={content} /> : null}

        {hasToolInvocations ? (
          <div className="mt-3 flex flex-col gap-1.5">
            {message.tool_invocations.map((invocation) => (
              <div
                key={`${invocation.tool_call_id}-${invocation.tool_name}`}
                className="flex flex-col items-start gap-1"
              >
                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusClasses(
                    invocation.status,
                  )}`}
                  title={`${toolLabel(invocation.tool_name)} · ${invocation.status}`}
                >
                  <ToolStatusIcon status={invocation.status} />
                  {toolLabel(invocation.tool_name)} ·{' '}
                  {TOOL_STATUS_LABELS[invocation.status]}
                  {invocation.latency_ms !== null ? (
                    <span className="opacity-60">{invocation.latency_ms} ms</span>
                  ) : null}
                </span>
                {invocation.status === 'FAILED' &&
                typeof invocation.output?.message === 'string' ? (
                  <span className="pl-1 text-xs text-red-700">
                    {invocation.output.message}
                  </span>
                ) : null}
              </div>
            ))}
          </div>
        ) : null}

        <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-stone-400">
          <span>{formatTime(message.created_at)}</span>
          {message.token_usage ? (
            <span>
              · {formatNumber(message.token_usage.total_tokens)} tokens
            </span>
          ) : null}
        </div>
      </div>
    </div>
  );
});
