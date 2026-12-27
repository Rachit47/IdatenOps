export interface CustomerProfile {
  user_id: number;
  prospect_id: number;
  display_name: string;
  email: string;
  city: string;
  preferred_contact_channel: string;
  contact_permission: string;
}

export interface CustomerPreferencesUpdateRequest {
  preferred_contact_channel?: "whatsapp_business" | "email" | "sms" | "in_app" | "unknown";
  contact_permission?: "permitted" | "unknown" | "do_not_contact";
}

export interface PublicVehicleRecord {
  listing_id: number;
  stock_number: string;
  location_id: number;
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
  inspection_status: string;
  listing_status: string;
  is_test_drive_ready: boolean;
  photo_keys: string[];
}

export interface CustomerEnquirySummary {
  lead_id?: number;
  lead_code?: string;
  stage?: string;
  location_id?: number;
  primary_listing_id?: number | null;
  created_at_utc?: string | null;
  [key: string]: unknown;
}

export interface CustomerNotification {
  notification_id: number;
  category: string;
  title: string;
  body: string;
  entity_type: string | null;
  entity_id: number | null;
  is_read: boolean;
  created_at_utc: string;
}

export interface SupportConversation {
  conversation_id: number;
  customer_user_id: number;
  subject: string;
  status: string;
  escalated_to_admin: boolean;
  created_at_utc: string;
}

export interface SupportMessage {
  message_id: number;
  conversation_id: number;
  sender_type: string;
  body_text: string;
  created_at_utc: string;
}
