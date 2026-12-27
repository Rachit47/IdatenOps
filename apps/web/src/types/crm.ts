export type LeadStage =
  | "new"
  | "attempted_contact"
  | "contacted"
  | "qualified"
  | "test_drive_requested"
  | "negotiation"
  | "won"
  | "lost"
  | "invalid";

export const ALLOWED_LEAD_STAGE_TRANSITIONS: Record<LeadStage, LeadStage[]> = {
  new: ["attempted_contact", "contacted", "qualified", "test_drive_requested", "lost", "invalid"],
  attempted_contact: ["contacted", "qualified", "test_drive_requested", "lost", "invalid"],
  contacted: ["qualified", "test_drive_requested", "negotiation", "lost", "invalid"],
  qualified: ["test_drive_requested", "negotiation", "won", "lost", "invalid"],
  test_drive_requested: ["qualified", "negotiation", "won", "lost", "invalid"],
  negotiation: ["won", "lost", "test_drive_requested"],
  won: [],
  lost: ["new"],
  invalid: [],
};

export interface ProspectCreateRequest {
  display_name: string;
  email?: string | null;
  phone_e164?: string | null;
  city: string;
  preferred_contact_channel?: string;
  contact_permission?: "permitted" | "unknown" | "do_not_contact";
  budget_min?: number | null;
  budget_max?: number | null;
  preferred_body_type?: string | null;
}

export interface ProspectRecord {
  prospect_id: number;
  tenant_id: number;
  prospect_code: string;
  display_name: string;
  email: string | null;
  phone_e164: string | null;
  city: string;
  preferred_contact_channel: string;
  contact_permission: string;
  budget_min: string | number | null;
  budget_max: string | number | null;
  preferred_make: string | null;
  preferred_model: string | null;
  preferred_body_type: string | null;
  preferred_fuel_type: string | null;
  preferred_transmission: string | null;
  purchase_timeframe: string;
}

export interface LeadCreateRequest {
  prospect_id: number;
  location_id: number;
  lead_source: string;
  assigned_team_member_id?: number | null;
  primary_listing_id?: number | null;
  requested_budget_min?: number | null;
  requested_budget_max?: number | null;
  requested_make?: string | null;
  requested_model?: string | null;
  requested_body_type?: string | null;
}

export interface LeadRecord {
  lead_id: number;
  tenant_id: number;
  lead_code: string;
  prospect_id: number;
  location_id: number;
  assigned_team_member_id: number | null;
  primary_listing_id: number | null;
  lead_source: string;
  stage: LeadStage;
  requested_budget_min: string | number | null;
  requested_budget_max: string | number | null;
  requested_make: string | null;
  requested_model: string | null;
  requested_body_type: string | null;
  requested_fuel_type: string | null;
  requested_transmission: string | null;
  purchase_timeframe: string;
  next_follow_up_at_utc: string | null;
  last_contact_at_utc: string | null;
  closed_at_utc: string | null;
  closed_reason: string | null;
  created_at_utc: string | null;
}

export interface LeadFilterQuery {
  stage?: LeadStage | "";
  location_id?: number | null;
  preferred_body_type?: string;
  search?: string;
  overdue_only?: boolean;
  sort_by?: "created_at" | "next_follow_up_at" | "stage" | "lead_id";
  sort_dir?: "asc" | "desc";
  page?: number;
  page_size?: number;
}

export interface LeadNoteRecord {
  lead_note_id: number;
  tenant_id: number;
  lead_id: number;
  author_user_id: number | null;
  author_type: string;
  note_text: string;
  is_private: boolean;
  created_at_utc: string;
}

export interface DuplicateCandidate {
  lead_id: number;
  lead_code: string;
  prospect_id: number;
  stage: LeadStage;
  match_reason: string;
}

export type TaskStatus = "open" | "in_progress" | "completed" | "cancelled";

export interface FollowUpTaskRecord {
  follow_up_task_id: number;
  tenant_id: number;
  task_code: string;
  lead_id: number;
  assigned_team_member_id: number | null;
  task_type: string;
  channel: string;
  title: string;
  task_instructions: string;
  priority: string;
  task_status: TaskStatus;
  due_at_utc: string;
  completed_at_utc: string | null;
  is_overdue?: boolean;
}

export interface ProposalDecisionResponse {
  proposal_id: number;
  proposal_status: string;
  action_type: string;
  decided_by: string;
  business_record_type: string | null;
  business_record_id: number | null;
  reason_code: string | null;
  replayed: boolean;
}

export interface AuditRecord {
  audit_log_id: number;
  tenant_id: number | null;
  actor_type: string;
  actor_label: string;
  actor_id: string | null;
  requesting_user_id: string | null;
  acting_agent_id: string | null;
  action_name: string;
  capability_name: string | null;
  target_type: string;
  target_id: number | null;
  action_outcome: string;
  validation_result: string | null;
  approval_ref: string | null;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  correlation_uuid: string | null;
  created_at_utc: string;
}
