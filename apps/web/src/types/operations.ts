export type ListingStatus =
  | "available"
  | "reserved"
  | "checked_out"
  | "sold"
  | "withdrawn";

export type InspectionStatus =
  | "not_started"
  | "in_progress"
  | "needs_review"
  | "passed"
  | "failed";

export const ALLOWED_LISTING_TRANSITIONS: Record<ListingStatus, ListingStatus[]> = {
  available: ["reserved", "sold", "withdrawn"],
  reserved: ["available", "sold", "withdrawn"],
  checked_out: [],
  sold: [],
  withdrawn: ["available"],
};

export interface VehicleModelCreateRequest {
  make: string;
  model_name: string;
  variant?: string;
  model_year?: number | null;
  fuel_type?: string | null;
  transmission?: string | null;
  body_type?: string | null;
}

export interface VehicleListingCreateRequest {
  stock_number: string;
  location_id: number;
  vehicle_model_id: number;
  registration_year: number;
  odometer_km?: number;
  asking_price: number;
  condition_grade?: string;
  inspection_status?: InspectionStatus;
  is_published?: boolean;
  public_summary?: string | null;
}

export interface VehicleListingRecord {
  listing_id: number;
  tenant_id: number;
  stock_number: string;
  location_id: number;
  vehicle_model_id: number;
  make: string;
  model_name: string;
  variant: string;
  fuel_type: string | null;
  transmission: string | null;
  body_type: string | null;
  registration_year: number;
  odometer_km: number;
  asking_price: string | number;
  condition_grade: string;
  inspection_status: InspectionStatus;
  listing_status: ListingStatus;
  is_published: boolean;
  public_summary: string | null;
  acquired_at: string | null;
  listed_at: string | null;
  sold_at_utc: string | null;
  age_days: number | null;
}

export interface InventoryFilterQuery {
  location_id?: number | null;
  make?: string;
  body_type?: string;
  listing_status?: ListingStatus | "";
  inspection_status?: InspectionStatus | "";
  min_price?: number | null;
  max_price?: number | null;
  page?: number;
  page_size?: number;
}

export type BookingStatus =
  | "scheduled"
  | "checked_out"
  | "returned"
  | "completed"
  | "cancelled"
  | "no_show";

export type ConfirmationStatus = "not_recorded" | "confirmed" | "declined";

export interface TestDriveSlotCreateRequest {
  location_id: number;
  starts_at_utc: string;
  ends_at_utc: string;
  turnaround_buffer_minutes?: number;
}

export interface TestDriveSlotRecord {
  test_drive_slot_id: number;
  tenant_id: number;
  slot_code: string;
  location_id: number;
  starts_at_utc: string;
  ends_at_utc: string;
  turnaround_buffer_minutes: number;
  slot_status: string;
}

export interface BookingLifecycleRecord {
  test_drive_booking_id: number;
  tenant_id: number;
  booking_code: string;
  location_id: number;
  lead_id: number;
  listing_id: number;
  assigned_team_member_id: number;
  test_drive_slot_id: number;
  slot_ends_at_utc: string;
  booking_status: BookingStatus;
  customer_confirmation_status: ConfirmationStatus;
  checked_out_at_utc: string | null;
  actual_return_at_utc: string | null;
  completed_at_utc: string | null;
  cancelled_at_utc: string | null;
  cancellation_reason: string | null;
  no_show_at_utc: string | null;
  completion_outcome: string | null;
  outcome_note: string | null;
  return_overdue: boolean;
  outcome_unresolved: boolean;
}

export type CommChannel = "whatsapp_business" | "email" | "sms" | "in_app";

export type DeliveryStatus =
  | "queued"
  | "sent"
  | "delivered"
  | "failed"
  | "blocked_consent"
  | "blocked_opt_out"
  | "escalated";

export interface DispatchMessageRequest {
  prospect_id: number;
  lead_id?: number | null;
  channel: CommChannel;
  template_code: string;
  variables?: Record<string, string>;
  idempotency_key: string;
  recipient_handle: string;
  is_routine_automated?: boolean;
}

export interface DeliveryRecord {
  comm_message_id: number;
  tenant_id: number;
  prospect_id: number;
  lead_id: number | null;
  source_proposal_id: number | null;
  channel: CommChannel;
  recipient_handle: string | null;
  template_code: string;
  provider_name: string;
  provider_message_id: string | null;
  idempotency_key: string;
  delivery_status: DeliveryStatus;
  retry_count: number;
  error_code: string | null;
  escalated: boolean;
  actor_type: string;
  actor_id: string;
  sent_at_utc: string | null;
  delivered_at_utc: string | null;
  replayed: boolean;
}

export type PolicyStatus = "draft" | "approved" | "rejected" | "archived";
export type PolicyAudience = "internal" | "customer_public" | "both";

export const ALLOWED_POLICY_TRANSITIONS: Record<PolicyStatus, PolicyStatus[]> = {
  draft: ["approved", "rejected"],
  rejected: ["draft", "archived"],
  approved: ["archived"],
  archived: [],
};

export interface PolicyVersionRecord {
  policy_document_id: number;
  document_code: string;
  title: string;
  version_label: string;
  status: PolicyStatus;
  audience: PolicyAudience;
  content_sha256: string | null;
  effective_from: string | null;
  effective_to: string | null;
  chunk_count: number;
  is_effective_today: boolean;
}

export interface IngestionJobRecord {
  job_id: number;
  tenant_id: number | null;
  policy_document_id: number | null;
  filename: string;
  job_status: "queued" | "processing" | "succeeded" | "failed";
  error_code: string | null;
  retry_count: number;
  updated_at_utc: string;
}
