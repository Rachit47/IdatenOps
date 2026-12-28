-- Migration 001: Multi-tenant, 5-identity auth, flexible permissions, AI governance
-- Status: PROPOSED / UNAPPLIED — Requires explicit user approval before running on any real DB.
-- Target: MySQL 8.0.19+ (InnoDB, utf8mb4_0900_ai_ci)
-- NOTE: Does NOT drop, truncate, or alter existing business data destructively.
--       New tenant_id columns are added NULLABLE first so existing single-retailer rows stay valid
--       until backfilled and verified against a disposable copy.

CREATE TABLE IF NOT EXISTS tenants (
  tenant_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_code VARCHAR(32) NOT NULL,
  display_name VARCHAR(160) NOT NULL,
  legal_name VARCHAR(200) NULL,
  primary_city VARCHAR(100) NULL,
  primary_state VARCHAR(100) NULL,
  timezone VARCHAR(64) NOT NULL DEFAULT 'Asia/Kolkata',
  plan_tier VARCHAR(32) NOT NULL DEFAULT 'standard',
  tenant_status VARCHAR(24) NOT NULL DEFAULT 'active',
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (tenant_id),
  UNIQUE KEY uq_tenant_code (tenant_code),
  KEY ix_tenant_status (tenant_status),
  CONSTRAINT chk_tenant_status CHECK (tenant_status IN ('active','suspended','onboarding','archived'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tenant_settings (
  tenant_id BIGINT UNSIGNED NOT NULL,
  default_autonomy_level TINYINT UNSIGNED NOT NULL DEFAULT 2,
  proposal_ttl_minutes INT UNSIGNED NOT NULL DEFAULT 1440,
  require_approval_for_comms BOOLEAN NOT NULL DEFAULT TRUE,
  enabled_channels JSON NULL,
  operating_hours JSON NULL,
  escalation_thresholds JSON NULL,
  settings_json JSON NULL,
  updated_by_user_id BIGINT UNSIGNED NULL,
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (tenant_id),
  CONSTRAINT fk_tenant_settings_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT chk_tenant_autonomy CHECK (default_autonomy_level IN (1, 2, 3)),
  CONSTRAINT chk_tenant_proposal_ttl CHECK (proposal_ttl_minutes BETWEEN 15 AND 10080)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_accounts (
  user_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NULL,
  identity_type VARCHAR(24) NOT NULL,
  email VARCHAR(255) NOT NULL,
  display_name VARCHAR(120) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  email_verified BOOLEAN NOT NULL DEFAULT FALSE,
  mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE,
  linked_team_member_id BIGINT UNSIGNED NULL,
  linked_prospect_id BIGINT UNSIGNED NULL,
  last_login_at DATETIME(3) NULL,
  failed_login_attempts SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  locked_until DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (user_id),
  UNIQUE KEY uq_user_email (email),
  KEY ix_user_tenant_identity (tenant_id, identity_type, is_active),
  CONSTRAINT fk_user_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_user_team_member FOREIGN KEY (linked_team_member_id)
    REFERENCES team_members(team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_user_prospect FOREIGN KEY (linked_prospect_id)
    REFERENCES prospects(prospect_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_identity_type CHECK (
    identity_type IN ('platform_admin','dealership_owner','dealership_admin','customer','ai_agent','system')
  ),
  CONSTRAINT chk_tenant_for_non_platform CHECK (
    identity_type = 'platform_admin' OR tenant_id IS NOT NULL
  )
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS permission_sets (
  permission_set_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NULL,
  set_code VARCHAR(64) NOT NULL,
  display_name VARCHAR(120) NOT NULL,
  description VARCHAR(300) NULL,
  is_system_default BOOLEAN NOT NULL DEFAULT FALSE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (permission_set_id),
  UNIQUE KEY uq_permission_set_tenant_code (tenant_id, set_code),
  CONSTRAINT fk_perm_set_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS permission_set_grants (
  permission_set_id BIGINT UNSIGNED NOT NULL,
  permission_code VARCHAR(80) NOT NULL,
  PRIMARY KEY (permission_set_id, permission_code),
  CONSTRAINT fk_perm_grant_set FOREIGN KEY (permission_set_id)
    REFERENCES permission_sets(permission_set_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_permission_sets (
  user_id BIGINT UNSIGNED NOT NULL,
  permission_set_id BIGINT UNSIGNED NOT NULL,
  assigned_by_user_id BIGINT UNSIGNED NULL,
  assigned_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (user_id, permission_set_id),
  CONSTRAINT fk_ups_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_ups_set FOREIGN KEY (permission_set_id)
    REFERENCES permission_sets(permission_set_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_permission_grants (
  user_id BIGINT UNSIGNED NOT NULL,
  permission_code VARCHAR(80) NOT NULL,
  granted_by_user_id BIGINT UNSIGNED NULL,
  granted_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (user_id, permission_code),
  CONSTRAINT fk_upg_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS teams (
  team_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  location_id BIGINT UNSIGNED NULL,
  team_code VARCHAR(40) NOT NULL,
  display_name VARCHAR(120) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (team_id),
  UNIQUE KEY uq_team_tenant_code (tenant_id, team_code),
  CONSTRAINT fk_team_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_team_location FOREIGN KEY (location_id)
    REFERENCES retail_locations(location_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS team_assignments (
  team_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  assigned_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (team_id, user_id),
  CONSTRAINT fk_ta_team FOREIGN KEY (team_id)
    REFERENCES teams(team_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_ta_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_location_assignments (
  user_id BIGINT UNSIGNED NOT NULL,
  location_id BIGINT UNSIGNED NOT NULL,
  assigned_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (user_id, location_id),
  CONSTRAINT fk_ula_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_ula_location FOREIGN KEY (location_id)
    REFERENCES retail_locations(location_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_sessions (
  session_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  tenant_id BIGINT UNSIGNED NULL,
  refresh_jti_sha256 CHAR(64) NOT NULL,
  device_label VARCHAR(120) NULL,
  ip_address VARCHAR(64) NULL,
  expires_at DATETIME(3) NOT NULL,
  revoked_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (session_id),
  UNIQUE KEY uq_session_refresh_hash (refresh_jti_sha256),
  KEY ix_session_user_active (user_id, revoked_at, expires_at),
  CONSTRAINT fk_session_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_invitations (
  invitation_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  email VARCHAR(255) NOT NULL,
  identity_type VARCHAR(24) NOT NULL,
  permission_codes JSON NULL,
  token_sha256 CHAR(64) NOT NULL,
  invited_by_user_id BIGINT UNSIGNED NOT NULL,
  expires_at DATETIME(3) NOT NULL,
  accepted_at DATETIME(3) NULL,
  revoked_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (invitation_id),
  UNIQUE KEY uq_invitation_token (token_sha256),
  KEY ix_invitation_tenant_email (tenant_id, email),
  CONSTRAINT fk_inv_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_inv_inviter FOREIGN KEY (invited_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_inv_identity_type CHECK (
    identity_type IN ('dealership_owner','dealership_admin','customer')
  )
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS password_reset_tokens (
  reset_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  token_sha256 CHAR(64) NOT NULL,
  expires_at DATETIME(3) NOT NULL,
  consumed_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (reset_id),
  UNIQUE KEY uq_reset_token (token_sha256),
  KEY ix_reset_user (user_id, consumed_at, expires_at),
  CONSTRAINT fk_reset_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS ai_agent_identities (
  agent_identity_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  agent_code VARCHAR(48) NOT NULL,
  display_name VARCHAR(120) NOT NULL,
  profile_type VARCHAR(32) NOT NULL,
  allowed_capabilities JSON NOT NULL,
  max_autonomy_level TINYINT UNSIGNED NOT NULL DEFAULT 2,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (agent_identity_id),
  UNIQUE KEY uq_agent_tenant_code (tenant_id, agent_code),
  UNIQUE KEY uq_agent_user (user_id),
  CONSTRAINT fk_agent_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_agent_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_agent_profile CHECK (profile_type IN ('operations_savitar','customer_assistant','system_worker')),
  CONSTRAINT chk_agent_autonomy CHECK (max_autonomy_level IN (1, 2, 3))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS workflow_controls (
  control_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  workflow_code VARCHAR(64) NOT NULL,
  autonomy_level TINYINT UNSIGNED NOT NULL DEFAULT 2,
  control_state VARCHAR(16) NOT NULL DEFAULT 'active',
  escalation_threshold_json JSON NULL,
  reason_note VARCHAR(300) NULL,
  updated_by_user_id BIGINT UNSIGNED NULL,
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (control_id),
  UNIQUE KEY uq_wf_control_tenant_code (tenant_id, workflow_code),
  CONSTRAINT fk_wfc_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT chk_wfc_autonomy CHECK (autonomy_level IN (1, 2, 3)),
  CONSTRAINT chk_wfc_state CHECK (control_state IN ('active','paused','restricted'))
) ENGINE=InnoDB;

-- Nullable additive tenant_id columns on core business tables (backfill before setting NOT NULL)
ALTER TABLE retail_locations ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER location_id, ADD KEY ix_location_tenant (tenant_id);
ALTER TABLE team_members ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER team_member_id, ADD KEY ix_member_tenant (tenant_id);
ALTER TABLE vehicle_listings ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER listing_id, ADD KEY ix_listing_tenant_status (tenant_id, listing_status);
ALTER TABLE prospects ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER prospect_id, ADD KEY ix_prospect_tenant (tenant_id);
ALTER TABLE sales_leads ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER lead_id, ADD KEY ix_lead_tenant_stage (tenant_id, stage, next_follow_up_at);
ALTER TABLE lead_activities ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER lead_activity_id, ADD KEY ix_activity_tenant (tenant_id, lead_id);
ALTER TABLE policy_documents ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER policy_document_id, ADD KEY ix_policy_tenant_status (tenant_id, status);
ALTER TABLE agent_runs ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER agent_run_id, ADD KEY ix_agent_run_tenant (tenant_id, run_status);
ALTER TABLE test_drive_slots ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER test_drive_slot_id, ADD KEY ix_slot_tenant (tenant_id, starts_at_utc);
ALTER TABLE action_proposals ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER action_proposal_id, ADD KEY ix_proposal_tenant_status (tenant_id, proposal_status);
ALTER TABLE test_drive_bookings ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER test_drive_booking_id, ADD KEY ix_booking_tenant_status (tenant_id, booking_status);
ALTER TABLE follow_up_tasks ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER follow_up_task_id, ADD KEY ix_task_tenant_status (tenant_id, task_status, due_at);

-- Extended attribution on audit_logs (human | ai_agent | system separation)
ALTER TABLE audit_logs
  ADD COLUMN tenant_id BIGINT UNSIGNED NULL AFTER audit_log_id,
  ADD COLUMN actor_id VARCHAR(64) NULL AFTER actor_label,
  ADD COLUMN requesting_user_id VARCHAR(64) NULL AFTER actor_id,
  ADD COLUMN acting_agent_id VARCHAR(64) NULL AFTER requesting_user_id,
  ADD COLUMN capability_name VARCHAR(80) NULL AFTER action_name,
  ADD COLUMN validation_result VARCHAR(32) NULL AFTER action_outcome,
  ADD COLUMN approval_ref VARCHAR(64) NULL AFTER validation_result,
  ADD KEY ix_audit_tenant_created (tenant_id, created_at);
