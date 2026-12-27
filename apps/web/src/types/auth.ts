export type IdentityType =
  | "platform_admin"
  | "dealership_owner"
  | "dealership_admin"
  | "customer"
  | "ai_agent"
  | "system";

export type ActorType = "human" | "ai_agent" | "system";

export interface AuthenticatedActor {
  user_id: number;
  tenant_id: number | null;
  identity_type: IdentityType;
  email: string;
  display_name: string;
  permissions: string[];
  team_ids: number[];
  location_ids: number[];
  linked_prospect_id: number | null;
  linked_team_member_id: number | null;
  acting_agent_code: string | null;
  requesting_user_id: number | null;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in_seconds: number;
}

export interface UserPublicProfile {
  user_id: number;
  tenant_id: number | null;
  identity_type: IdentityType;
  email: string;
  display_name: string;
  is_active: boolean;
  permissions: string[];
  team_ids: number[];
  location_ids: number[];
  linked_prospect_id: number | null;
  linked_team_member_id: number | null;
}

export interface LoginRequest {
  email: string;
  password: string;
  tenant_id?: number;
  device_label?: string;
}

export interface LoginResponse {
  tokens: TokenPair;
  user: UserPublicProfile;
}

export interface DealershipRegisterRequest {
  tenant_code: string;
  display_name: string;
  legal_name?: string;
  primary_city?: string;
  primary_state?: string;
  timezone?: string;
  owner_email: string;
  owner_display_name: string;
  owner_password: string;
}

export interface DealershipRegisterResponse {
  tenant_id: number;
  owner_user_id: number;
}

export interface InvitationRequest {
  email: string;
  identity_type: IdentityType;
  permission_codes: string[];
  expires_in_hours?: number;
}

/**
 * Matches backend C-01 hardening: production omits raw invitation_token
 * and sets delivery_status = "out_of_band_required".
 */
export interface InvitationResponse {
  invitation_id: number;
  invitation_token: string | null;
  delivery_status: string;
}

export interface AcceptInvitationRequest {
  token: string;
  display_name: string;
  password: string;
}

export interface PasswordResetRequest {
  email: string;
  tenant_id?: number;
}

export interface PasswordResetConfirmRequest {
  token: string;
  new_password: string;
}
