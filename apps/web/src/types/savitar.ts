export type SavitarCoreState =
  | "idle"
  | "listening"
  | "transcribing"
  | "thinking"
  | "acting"
  | "speaking"
  | "confirmation"
  | "blocked";

export type AssistantStreamEventType =
  | "run_started"
  | "intent_identified"
  | "plan_created"
  | "step_started"
  | "tool_started"
  | "tool_completed"
  | "evidence_found"
  | "decision_ready"
  | "navigation_requested"
  | "proposal_created"
  | "approval_required"
  | "action_executed"
  | "run_completed"
  | "run_failed";

export interface AssistantStreamEvent {
  run_uuid: string;
  sequence: number;
  event_type: AssistantStreamEventType;
  summary: string;
  data: Record<string, unknown>;
  timestamp_utc: string;
}

export type UICommandName =
  | "OPEN_DASHBOARD"
  | "NAVIGATE_RECORD"
  | "SEARCH_LEADS"
  | "SEARCH_INVENTORY"
  | "APPLY_FILTER"
  | "SELECT_RECORD"
  | "HIGHLIGHT_FIELD"
  | "OPEN_TIMELINE"
  | "SHOW_EVIDENCE"
  | "SHOW_RECOMMENDATION"
  | "SHOW_PROPOSAL"
  | "REQUEST_APPROVAL"
  | "REJECT_PROPOSAL"
  | "CANCEL_INTERACTION"
  | "REFRESH_VIEW"
  | "GET_BUSINESS_INSIGHTS";

export interface StructuredUICommand {
  command: UICommandName;
  dashboard?: string | null;
  entity_type?: string | null;
  entity_id?: number | null;
  field_name?: string | null;
  filters?: Record<string, string | number | boolean>;
  query_text?: string | null;
  requires_human_confirmation: boolean;
}
