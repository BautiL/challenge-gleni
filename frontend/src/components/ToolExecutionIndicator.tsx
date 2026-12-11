import {
  CheckCircle2,
  Clock3,
  Loader2,
  Search,
  Sprout,
  Stethoscope,
  Wrench,
  XCircle,
} from 'lucide-react';
import { toolActivityLabel } from '../utils/tools';
import type { ActiveToolState } from '../types/chat';

function ToolIcon({ toolName }: { toolName: string }) {
  if (
    toolName === 'find_veterinarians' ||
    toolName === 'find_adoption_centers'
  ) {
    return <Search className="h-3.5 w-3.5" aria-hidden="true" />;
  }
  if (toolName === 'list_social_accounts') {
    return <Sprout className="h-3.5 w-3.5" aria-hidden="true" />;
  }
  if (toolName === 'query_pet_care') {
    return <Stethoscope className="h-3.5 w-3.5" aria-hidden="true" />;
  }
  return <Wrench className="h-3.5 w-3.5" aria-hidden="true" />;
}

interface ToolExecutionIndicatorProps {
  tool: ActiveToolState;
}

/**
 * Discreet pill shown over the assistant message while a tool is running.
 * The chat hook clears ``activeTool`` as soon as the first response token
 * arrives, so it never competes with the streamed answer.
 */
export function ToolExecutionIndicator({ tool }: ToolExecutionIndicatorProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="mb-2 inline-flex max-w-full items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-800"
    >
      <span className="relative flex h-4 w-4 shrink-0 items-center justify-center">
        <span className="absolute inset-0 animate-ping rounded-full bg-emerald-400/40" />
        <ToolIcon toolName={tool.toolName} />
      </span>
      <span className="truncate">{toolActivityLabel(tool.toolName)}</span>
      <Loader2
        className="h-3 w-3 shrink-0 animate-spin text-emerald-600"
        aria-hidden="true"
      />
    </div>
  );
}

const STATUS_ICONS = {
  EXECUTED: CheckCircle2,
  FAILED: XCircle,
  PENDING: Clock3,
  APPROVED: CheckCircle2,
  REJECTED: XCircle,
} as const;

export function ToolStatusIcon({ status }: { status: keyof typeof STATUS_ICONS }) {
  const Icon = STATUS_ICONS[status];
  return <Icon className="h-3 w-3" aria-hidden="true" />;
}
