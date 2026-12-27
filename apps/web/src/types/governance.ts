export type AutonomyLevel = 1 | 2 | 3;
export type WorkflowControlState = "active" | "paused" | "restricted";

export const AUTONOMY_LEVEL_LABELS: Record<AutonomyLevel, string> = {
  1: "Autonomous (bounded)",
  2: "Human approval required",
  3: "Restricted (blocked)",
};

export interface StaffPerformanceRow {
  team_member_id: number;
  display_name: string;
  leads_assigned: number;
  leads_won: number;
  tasks_completed: number;
  test_drives_completed: number;
}

export interface InventoryAgeingBuckets {
  days_0_to_30: number;
  days_31_to_60: number;
  days_61_to_90: number;
  days_over_90: number;
}

export interface BusinessReportsSnapshot {
  tenant_id: number;
  total_leads: number;
  new_leads: number;
  overdue_leads: number;
  won_leads: number;
  lead_conversion_rate: number;
  avg_lead_response_minutes: number | null;
  total_tasks: number;
  completed_tasks: number;
  follow_up_completion_rate: number;
  test_drives_booked: number;
  test_drives_completed: number;
  test_drive_completion_rate: number;
  staff_performance: StaffPerformanceRow[];
  inventory_ageing: InventoryAgeingBuckets;
  stock_available: number;
  stock_reserved: number;
  stock_sold: number;
  stock_withdrawn: number;
  vehicle_turnover_rate: number;
  pending_proposals: number;
}

export interface OperationalAlert {
  severity: "info" | "warning" | "critical";
  alert_code: string;
  message: string;
  count: number;
}

export interface WorkflowControlRecord {
  workflow_code: string;
  title: string;
  autonomy_level: AutonomyLevel;
  control_state: WorkflowControlState;
  non_overridable_restricted: boolean;
  reason_note: string | null;
}

export interface OwnerDashboardSnapshot {
  tenant_id: number;
  reports: BusinessReportsSnapshot;
  alerts: OperationalAlert[];
  failed_workflows_count: number;
  ai_runs_count: number;
  automation_controls: WorkflowControlRecord[];
  telemetry: Record<string, unknown>;
}

export interface DealershipProfile {
  tenant_id: number;
  tenant_code: string;
  display_name: string;
  legal_name: string | null;
  primary_city: string | null;
  primary_state: string | null;
  timezone: string;
  plan_tier: string;
  tenant_status: string;
}

export interface RetailLocationRecord {
  location_id: number;
  tenant_id: number | null;
  location_code: string;
  location_name: string;
  city: string;
  state: string;
  timezone: string;
  is_active: boolean;
}

export interface TeamRecord {
  team_id: number;
  tenant_id: number;
  location_id: number | null;
  team_code: string;
  display_name: string;
  is_active: boolean;
}

export interface InvitationCreateRequest {
  email: string;
  identity_type: "dealership_owner" | "dealership_admin" | "customer";
  permission_codes: string[];
  expires_in_hours?: number;
}

export interface InvitationCreateResponse {
  invitation_id: number;
  invitation_token: string | null;
  delivery_status: string;
}

export type MemoryScope = "session" | "business";

export interface MemoryEntryRecord {
  memory_id: number;
  tenant_id: number;
  user_id: number | null;
  memory_scope: MemoryScope;
  memory_key: string;
  memory_value: Record<string, unknown>;
  is_deleted: boolean;
  updated_at_utc: string;
}
