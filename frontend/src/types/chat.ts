/**
 * TypeScript contracts mirroring the backend Pydantic DTOs.
 *
 * Every field keeps the backend's snake_case naming so responses can be used
 * without any translation layer. Internal UI-only state lives at the bottom of
 * the file and is clearly separated from the wire contracts.
 */

export type Role = 'SYSTEM' | 'USER' | 'ASSISTANT' | 'TOOL';

export type ConversationStatus = 'ACTIVE' | 'ARCHIVED' | 'SUSPENDED';

export type ToolInvocationStatus =
  | 'PENDING'
  | 'APPROVED'
  | 'REJECTED'
  | 'EXECUTED'
  | 'FAILED';

export type DwellingType =
  | 'SMALL_APARTMENT'
  | 'LARGE_APARTMENT'
  | 'HOUSE_NO_YARD'
  | 'HOUSE_WITH_YARD';

export interface GeoLocation {
  latitude: number;
  longitude: number;
  neighborhood_or_city: string | null;
}

export interface HouseholdProfile {
  dwelling_type: DwellingType | null;
  has_children: boolean | null;
  has_other_pets: boolean | null;
  daily_hours_alone: number | null;
}

export interface AdopterContext {
  location: GeoLocation | null;
  household: HouseholdProfile | null;
}

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  estimated_cost: string;
}

export interface ToolInvocation {
  id: number | null;
  tool_call_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  status: ToolInvocationStatus;
  output: Record<string, unknown> | null;
  latency_ms: number | null;
}

export interface Message {
  id: number | null;
  sequence_number: number;
  role: Role;
  content: string | null;
  tool_call_id: string | null;
  token_usage: TokenUsage | null;
  tool_invocations: ToolInvocation[];
  created_at: string;
}

export interface Conversation {
  id: number;
  user_id: number;
  agent_profile_id: number;
  status: ConversationStatus;
  rolling_summary: string | null;
  adopter_context: AdopterContext;
  messages: Message[];
}

/* ------------------------------------------------------------------ */
/* REST payloads                                                       */
/* ------------------------------------------------------------------ */

export interface CreateConversationInput {
  agent_profile_name?: string;
  location?: GeoLocation;
  household?: HouseholdProfile;
}

export interface SendMessagePayload {
  content: string;
  location?: GeoLocation | null;
  household?: HouseholdProfile | null;
}

/**
 * ``location: null`` clears the stored location and ``household: null`` clears
 * the stored household. Omitted fields are left untouched by the backend.
 */
export interface ContextPatch {
  location?: GeoLocation | null;
  household?: HouseholdProfile | null;
}

/* ------------------------------------------------------------------ */
/* SSE events emitted by ``/conversations/{id}/messages``               */
/* ------------------------------------------------------------------ */

export interface TokenStreamEvent {
  type: 'token';
  text: string;
}

export interface ToolCallStreamEvent {
  type: 'tool_call';
  tool_call_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
}

export interface ToolResultStreamEvent {
  type: 'tool_result';
  tool_call_id: string;
  tool_name: string;
  status: ToolInvocationStatus;
  output: Record<string, unknown>;
  latency_ms: number;
}

export interface DoneStreamEvent {
  type: 'done';
  conversation_id: number;
  message_id: number | null;
  usage: TokenUsage | null;
}

export interface ErrorStreamEvent {
  type: 'error';
  code: string;
  message: string;
  recoverable: boolean;
}

export type StreamEvent =
  | TokenStreamEvent
  | ToolCallStreamEvent
  | ToolResultStreamEvent
  | DoneStreamEvent
  | ErrorStreamEvent;

/* ------------------------------------------------------------------ */
/* UI-only state                                                       */
/* ------------------------------------------------------------------ */

export interface ActiveToolState {
  toolCallId: string;
  toolName: string;
  arguments: Record<string, unknown>;
  startedAt: number;
}

export interface ChatErrorState {
  code: string;
  message: string;
  recoverable: boolean;
  retryable: boolean;
}
