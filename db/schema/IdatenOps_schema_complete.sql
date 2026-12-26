-- IdatenOps: Complete End-to-End Multi-Tenant SaaS Schema for MySQL 8.0.19+
-- Canonical fresh-install schema equivalent to:
--   IdatenOps_schema.sql (original 16-table Phase 1-9 single-retailer baseline)
--   + Migration 001 (multi-tenant, 5-identity auth, flexible permissions, AI governance)
--   + Migration 002 (customer portal, controlled comms, 2-level memory, ingestion jobs, BI indexes)
--   + Migration 003 (policy audience, chunk provenance, vector_index_registry, publish control,
--                    reschedule link, audit actor check, composite tenant-aware uniqueness)
--   + Migration 004 (tenant-scoped user email, prospect/user contacts, comms approval link,
--                    double-checkout guard, booking timestamp checks, composite tenant FKs,
--                    human-approval CHECK, linked-identity hygiene, vehicle_models uniqueness,
--                    missing operational FKs, and audit actor index)
--
-- Scope: 45 InnoDB tables (utf8mb4_0900_ai_ci).
--        Shared global catalog: vehicle_models (no tenant_id).
--        All dealership operational tables: tenant_id NOT NULL with composite tenant-aware UNIQUE keys.
-- Run ONLY against a fresh disposable/target database. For upgrading an existing Phase 9 database,
-- use migrations 001 -> 002 -> 003 in sequence after taking a full mysqldump backup.

CREATE DATABASE IF NOT EXISTS IdatenOps
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE IdatenOps;

-- ============================================================================
-- SECTION 1: TENANCY, SETTINGS, 5-IDENTITY AUTH & FLEXIBLE PERMISSIONS
-- ============================================================================

CREATE TABLE tenants (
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

CREATE TABLE tenant_settings (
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

CREATE TABLE retail_locations (
  location_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  location_code VARCHAR(24) NOT NULL,
  location_name VARCHAR(160) NOT NULL,
  city VARCHAR(100) NOT NULL,
  state VARCHAR(100) NOT NULL,
  timezone VARCHAR(64) NOT NULL DEFAULT 'Asia/Kolkata',
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (location_id),
  UNIQUE KEY uq_tenant_location_code (tenant_id, location_code),
  UNIQUE KEY uq_tenant_location_pair (tenant_id, location_id),
  KEY ix_location_city_active (tenant_id, city, is_active),
  CONSTRAINT fk_location_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE team_members (
  team_member_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  location_id BIGINT UNSIGNED NOT NULL,
  staff_code VARCHAR(24) NOT NULL,
  display_name VARCHAR(120) NOT NULL,
  job_title VARCHAR(80) NOT NULL DEFAULT 'staff_member',
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  is_test_drive_eligible BOOLEAN NOT NULL DEFAULT FALSE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (team_member_id),
  UNIQUE KEY uq_tenant_staff_code (tenant_id, staff_code),
  UNIQUE KEY uq_tenant_team_member_pair (tenant_id, team_member_id),
  KEY ix_member_location_active (tenant_id, location_id, is_active),
  CONSTRAINT fk_member_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_member_location FOREIGN KEY (location_id)
    REFERENCES retail_locations(location_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB;

-- Shared global vehicle catalog (intentionally NOT tenant-scoped).
CREATE TABLE vehicle_models (
  vehicle_model_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  make VARCHAR(80) NOT NULL,
  model_name VARCHAR(100) NOT NULL,
  variant VARCHAR(120) NOT NULL DEFAULT '',
  model_year SMALLINT UNSIGNED NULL,
  fuel_type VARCHAR(24) NULL,
  transmission VARCHAR(24) NULL,
  body_type VARCHAR(32) NULL,
  model_year_key SMALLINT UNSIGNED GENERATED ALWAYS AS (COALESCE(model_year, 0)) STORED,
  fuel_type_key VARCHAR(24) GENERATED ALWAYS AS (COALESCE(LOWER(fuel_type), '')) STORED,
  transmission_key VARCHAR(24) GENERATED ALWAYS AS (COALESCE(LOWER(transmission), '')) STORED,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (vehicle_model_id),
  UNIQUE KEY uq_vehicle_model_identity (make, model_name, variant, model_year_key, fuel_type_key, transmission_key),
  KEY ix_model_search (make, model_name)
) ENGINE=InnoDB;

CREATE TABLE vehicle_listings (
  listing_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  stock_number VARCHAR(32) NOT NULL,
  location_id BIGINT UNSIGNED NOT NULL,
  vehicle_model_id BIGINT UNSIGNED NOT NULL,
  registration_year SMALLINT UNSIGNED NOT NULL,
  odometer_km INT UNSIGNED NOT NULL DEFAULT 0,
  asking_price DECIMAL(12,2) NOT NULL,
  condition_grade VARCHAR(24) NOT NULL DEFAULT 'needs_review',
  inspection_status VARCHAR(24) NOT NULL DEFAULT 'not_started',
  listing_status VARCHAR(24) NOT NULL DEFAULT 'available',
  is_published BOOLEAN NOT NULL DEFAULT FALSE,
  public_summary VARCHAR(600) NULL,
  acquired_at DATE NULL,
  listed_at DATE NULL,
  sold_at DATETIME(3) NULL,
  data_origin VARCHAR(32) NOT NULL DEFAULT 'application',
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (listing_id),
  UNIQUE KEY uq_tenant_stock_number (tenant_id, stock_number),
  UNIQUE KEY uq_tenant_listing_pair (tenant_id, listing_id),
  KEY ix_listing_queue (tenant_id, location_id, listing_status, inspection_status),
  KEY ix_listing_public_browse (tenant_id, is_published, listing_status),
  KEY ix_listing_ageing (tenant_id, listing_status, acquired_at),
  KEY ix_listing_model_status (vehicle_model_id, listing_status),
  CONSTRAINT fk_listing_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_listing_location FOREIGN KEY (location_id)
    REFERENCES retail_locations(location_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_listing_model FOREIGN KEY (vehicle_model_id)
    REFERENCES vehicle_models(vehicle_model_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_listing_price CHECK (asking_price > 0),
  CONSTRAINT chk_listing_status CHECK (listing_status IN ('available','reserved','sold','withdrawn')),
  CONSTRAINT chk_inspection_status CHECK (inspection_status IN ('not_started','in_progress','passed','needs_review','failed'))
) ENGINE=InnoDB;

CREATE TABLE prospects (
  prospect_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  prospect_code VARCHAR(32) NOT NULL,
  display_name VARCHAR(120) NOT NULL,
  email VARCHAR(255) NULL,
  phone_e164 VARCHAR(20) NULL,
  city VARCHAR(100) NOT NULL,
  preferred_contact_channel VARCHAR(24) NOT NULL DEFAULT 'unknown',
  contact_permission VARCHAR(24) NOT NULL DEFAULT 'unknown',
  budget_min DECIMAL(12,2) NULL,
  budget_max DECIMAL(12,2) NULL,
  preferred_make VARCHAR(80) NULL,
  preferred_model VARCHAR(100) NULL,
  preferred_body_type VARCHAR(32) NULL,
  preferred_fuel_type VARCHAR(24) NULL,
  preferred_transmission VARCHAR(24) NULL,
  purchase_timeframe VARCHAR(32) NOT NULL DEFAULT 'unknown',
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (prospect_id),
  UNIQUE KEY uq_tenant_prospect_code (tenant_id, prospect_code),
  UNIQUE KEY uq_tenant_prospect_pair (tenant_id, prospect_id),
  KEY ix_prospect_city (tenant_id, city),
  KEY ix_prospect_tenant_email (tenant_id, email),
  KEY ix_prospect_tenant_phone (tenant_id, phone_e164),
  KEY ix_prospect_permission (tenant_id, contact_permission),
  CONSTRAINT fk_prospect_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_prospect_budget CHECK (
    (budget_min IS NULL OR budget_min >= 0) AND
    (budget_max IS NULL OR budget_max >= 0) AND
    (budget_min IS NULL OR budget_max IS NULL OR budget_max >= budget_min)
  ),
  CONSTRAINT chk_contact_permission CHECK (contact_permission IN ('permitted','unknown','do_not_contact'))
) ENGINE=InnoDB;

CREATE TABLE user_accounts (
  user_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NULL,
  tenant_scope_key BIGINT UNSIGNED GENERATED ALWAYS AS (COALESCE(tenant_id, 0)) STORED,
  identity_type VARCHAR(24) NOT NULL,
  email VARCHAR(255) NOT NULL,
  phone_e164 VARCHAR(20) NULL,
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
  UNIQUE KEY uq_user_tenant_email (tenant_scope_key, email),
  UNIQUE KEY uq_tenant_user_pair (tenant_id, user_id),
  UNIQUE KEY uq_user_linked_team_member (linked_team_member_id),
  UNIQUE KEY uq_user_linked_prospect (linked_prospect_id),
  KEY ix_user_tenant_identity (tenant_id, identity_type, is_active),
  CONSTRAINT fk_user_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_user_team_member FOREIGN KEY (linked_team_member_id)
    REFERENCES team_members(team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_user_prospect FOREIGN KEY (linked_prospect_id)
    REFERENCES prospects(prospect_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_user_single_entity_link CHECK (
    linked_team_member_id IS NULL OR linked_prospect_id IS NULL
  ),
  CONSTRAINT chk_identity_type CHECK (
    identity_type IN ('platform_admin','dealership_owner','dealership_admin','customer','ai_agent','system')
  ),
  CONSTRAINT chk_tenant_for_non_platform CHECK (
    identity_type = 'platform_admin' OR tenant_id IS NOT NULL
  )
) ENGINE=InnoDB;

ALTER TABLE tenant_settings
  ADD CONSTRAINT fk_tenant_settings_updater FOREIGN KEY (updated_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;

CREATE TABLE permission_sets (
  permission_set_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NULL,
  tenant_scope_key BIGINT UNSIGNED GENERATED ALWAYS AS (COALESCE(tenant_id, 0)) STORED,
  set_code VARCHAR(64) NOT NULL,
  display_name VARCHAR(120) NOT NULL,
  description VARCHAR(300) NULL,
  is_system_default BOOLEAN NOT NULL DEFAULT FALSE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (permission_set_id),
  UNIQUE KEY uq_perm_set_scope_code (tenant_scope_key, set_code),
  CONSTRAINT fk_perm_set_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE permission_set_grants (
  permission_set_id BIGINT UNSIGNED NOT NULL,
  permission_code VARCHAR(80) NOT NULL,
  PRIMARY KEY (permission_set_id, permission_code),
  CONSTRAINT fk_perm_grant_set FOREIGN KEY (permission_set_id)
    REFERENCES permission_sets(permission_set_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE user_permission_sets (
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

CREATE TABLE user_permission_grants (
  user_id BIGINT UNSIGNED NOT NULL,
  permission_code VARCHAR(80) NOT NULL,
  granted_by_user_id BIGINT UNSIGNED NULL,
  granted_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (user_id, permission_code),
  CONSTRAINT fk_upg_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE teams (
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

CREATE TABLE team_assignments (
  team_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  assigned_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (team_id, user_id),
  CONSTRAINT fk_ta_team FOREIGN KEY (team_id)
    REFERENCES teams(team_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_ta_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE user_location_assignments (
  user_id BIGINT UNSIGNED NOT NULL,
  location_id BIGINT UNSIGNED NOT NULL,
  assigned_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (user_id, location_id),
  CONSTRAINT fk_ula_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_ula_location FOREIGN KEY (location_id)
    REFERENCES retail_locations(location_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE user_sessions (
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

CREATE TABLE user_invitations (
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

CREATE TABLE password_reset_tokens (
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

CREATE TABLE ai_agent_identities (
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

CREATE TABLE workflow_controls (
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
  CONSTRAINT fk_wfc_updater FOREIGN KEY (updated_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT chk_wfc_autonomy CHECK (autonomy_level IN (1, 2, 3)),
  CONSTRAINT chk_wfc_state CHECK (control_state IN ('active','paused','restricted'))
) ENGINE=InnoDB;

-- ============================================================================
-- SECTION 2: CRM, LEADS, ACTIVITIES, NOTES, INVENTORY MEDIA
-- ============================================================================

CREATE TABLE sales_leads (
  lead_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  lead_code VARCHAR(32) NOT NULL,
  prospect_id BIGINT UNSIGNED NOT NULL,
  location_id BIGINT UNSIGNED NOT NULL,
  assigned_team_member_id BIGINT UNSIGNED NULL,
  primary_listing_id BIGINT UNSIGNED NULL,
  lead_source VARCHAR(32) NOT NULL,
  stage VARCHAR(32) NOT NULL DEFAULT 'new',
  requested_budget_min DECIMAL(12,2) NULL,
  requested_budget_max DECIMAL(12,2) NULL,
  requested_make VARCHAR(80) NULL,
  requested_model VARCHAR(100) NULL,
  requested_body_type VARCHAR(32) NULL,
  requested_fuel_type VARCHAR(24) NULL,
  requested_transmission VARCHAR(24) NULL,
  purchase_timeframe VARCHAR(32) NOT NULL DEFAULT 'unknown',
  next_follow_up_at DATETIME(3) NULL,
  last_contact_at DATETIME(3) NULL,
  closed_at DATETIME(3) NULL,
  closed_reason VARCHAR(300) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (lead_id),
  UNIQUE KEY uq_tenant_lead_code (tenant_id, lead_code),
  UNIQUE KEY uq_tenant_lead_pair (tenant_id, lead_id),
  KEY ix_lead_recovery_queue (tenant_id, stage, next_follow_up_at, location_id),
  KEY ix_lead_assignee (tenant_id, assigned_team_member_id, stage, next_follow_up_at),
  KEY ix_lead_prospect (tenant_id, prospect_id, created_at),
  KEY ix_lead_bi_created (tenant_id, created_at, stage),
  CONSTRAINT fk_lead_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_lead_prospect FOREIGN KEY (tenant_id, prospect_id)
    REFERENCES prospects(tenant_id, prospect_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_lead_location FOREIGN KEY (tenant_id, location_id)
    REFERENCES retail_locations(tenant_id, location_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_lead_assignee FOREIGN KEY (tenant_id, assigned_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_lead_listing FOREIGN KEY (tenant_id, primary_listing_id)
    REFERENCES vehicle_listings(tenant_id, listing_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_lead_budget CHECK (
    (requested_budget_min IS NULL OR requested_budget_min >= 0) AND
    (requested_budget_max IS NULL OR requested_budget_max >= 0) AND
    (requested_budget_min IS NULL OR requested_budget_max IS NULL OR requested_budget_max >= requested_budget_min)
  ),
  CONSTRAINT chk_lead_stage CHECK (stage IN ('new','attempted_contact','contacted','qualified','test_drive_requested','negotiation','won','lost','invalid'))
) ENGINE=InnoDB;

CREATE TABLE lead_activities (
  lead_activity_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  lead_id BIGINT UNSIGNED NOT NULL,
  recorded_by_team_member_id BIGINT UNSIGNED NULL,
  activity_type VARCHAR(48) NOT NULL,
  direction VARCHAR(16) NOT NULL DEFAULT 'internal',
  channel VARCHAR(24) NOT NULL DEFAULT 'unknown',
  outcome VARCHAR(32) NOT NULL DEFAULT 'not_applicable',
  summary_text VARCHAR(1000) NOT NULL,
  unstructured_note TEXT NULL,
  occurred_at DATETIME(3) NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  data_origin VARCHAR(32) NOT NULL DEFAULT 'application',
  PRIMARY KEY (lead_activity_id),
  KEY ix_activity_timeline (tenant_id, lead_id, occurred_at, lead_activity_id),
  KEY ix_activity_type_time (tenant_id, activity_type, occurred_at),
  CONSTRAINT fk_activity_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_activity_lead FOREIGN KEY (lead_id)
    REFERENCES sales_leads(lead_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_activity_staff FOREIGN KEY (recorded_by_team_member_id)
    REFERENCES team_members(team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE lead_notes (
  lead_note_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  lead_id BIGINT UNSIGNED NOT NULL,
  author_user_id BIGINT UNSIGNED NULL,
  author_type VARCHAR(16) NOT NULL DEFAULT 'human',
  note_text TEXT NOT NULL,
  is_private BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (lead_note_id),
  KEY ix_lead_notes_lead (tenant_id, lead_id, created_at),
  CONSTRAINT fk_ln_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_ln_lead FOREIGN KEY (lead_id)
    REFERENCES sales_leads(lead_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_ln_author_user FOREIGN KEY (author_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT chk_ln_author_type CHECK (author_type IN ('human','ai_agent','system'))
) ENGINE=InnoDB;

CREATE TABLE vehicle_media (
  media_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  listing_id BIGINT UNSIGNED NOT NULL,
  media_type VARCHAR(24) NOT NULL,
  storage_key VARCHAR(255) NOT NULL,
  mime_type VARCHAR(80) NOT NULL,
  size_bytes INT UNSIGNED NOT NULL,
  sort_order SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_public BOOLEAN NOT NULL DEFAULT FALSE,
  caption VARCHAR(240) NULL,
  uploaded_by_user_id BIGINT UNSIGNED NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (media_id),
  UNIQUE KEY uq_media_storage_key (storage_key),
  KEY ix_media_listing_public (tenant_id, listing_id, is_public, sort_order),
  CONSTRAINT fk_vm_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_vm_listing FOREIGN KEY (listing_id)
    REFERENCES vehicle_listings(listing_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_vm_uploader FOREIGN KEY (uploaded_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT chk_vm_type CHECK (media_type IN ('photo','inspection_report','document','video'))
) ENGINE=InnoDB;

-- ============================================================================
-- SECTION 3: AUTHORITATIVE KNOWLEDGE BASE, CHUNKS & VECTOR INDEX REGISTRY
-- ============================================================================

CREATE TABLE policy_documents (
  policy_document_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  document_code VARCHAR(100) NOT NULL,
  title VARCHAR(200) NOT NULL,
  version_label VARCHAR(40) NOT NULL,
  source_path VARCHAR(500) NOT NULL,
  content_sha256 CHAR(64) NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'draft',
  audience VARCHAR(24) NOT NULL DEFAULT 'internal',
  effective_from DATE NULL,
  effective_to DATE NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (policy_document_id),
  UNIQUE KEY uq_tenant_policy_version (tenant_id, document_code, version_label),
  KEY ix_policy_tenant_audience_status (tenant_id, audience, status, effective_from, effective_to),
  CONSTRAINT fk_policy_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_policy_status CHECK (status IN ('draft','approved','rejected','archived')),
  CONSTRAINT chk_policy_audience CHECK (audience IN ('internal','customer_public','both')),
  CONSTRAINT chk_policy_dates CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from)
) ENGINE=InnoDB;

CREATE TABLE policy_chunks (
  policy_chunk_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  policy_document_id BIGINT UNSIGNED NOT NULL,
  chunk_index INT UNSIGNED NOT NULL,
  section_title VARCHAR(240) NULL,
  page_start INT UNSIGNED NULL,
  page_end INT UNSIGNED NULL,
  chunk_text MEDIUMTEXT NOT NULL,
  vector_record_id VARCHAR(120) NULL,
  embedding_model VARCHAR(120) NULL,
  embedding_dimensions SMALLINT UNSIGNED NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (policy_chunk_id),
  UNIQUE KEY uq_policy_chunk_index (policy_document_id, chunk_index),
  UNIQUE KEY uq_vector_record_id (vector_record_id),
  CONSTRAINT fk_chunk_policy FOREIGN KEY (policy_document_id)
    REFERENCES policy_documents(policy_document_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT chk_policy_chunk_pages CHECK (
    (page_start IS NULL AND page_end IS NULL) OR
    (page_start IS NOT NULL AND page_end IS NOT NULL AND page_start >= 1 AND page_end >= page_start)
  ),
  CONSTRAINT chk_policy_chunk_dims CHECK (embedding_dimensions IS NULL OR embedding_dimensions > 0)
) ENGINE=InnoDB;

CREATE TABLE policy_ingestion_jobs (
  job_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  policy_document_id BIGINT UNSIGNED NULL,
  filename VARCHAR(200) NOT NULL,
  content_sha256 CHAR(64) NULL,
  job_status VARCHAR(24) NOT NULL DEFAULT 'queued',
  error_code VARCHAR(80) NULL,
  retry_count SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (job_id),
  KEY ix_pij_tenant_status (tenant_id, job_status, created_at),
  CONSTRAINT fk_pij_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_pij_policy_doc FOREIGN KEY (policy_document_id)
    REFERENCES policy_documents(policy_document_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT chk_pij_status CHECK (job_status IN ('queued','processing','succeeded','failed'))
) ENGINE=InnoDB;

CREATE TABLE vector_index_registry (
  registry_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  collection_name VARCHAR(128) NOT NULL,
  tenant_id BIGINT UNSIGNED NULL,
  embedding_model VARCHAR(120) NOT NULL,
  embedding_dimensions SMALLINT UNSIGNED NOT NULL,
  distance_metric VARCHAR(24) NOT NULL DEFAULT 'cosine',
  metadata_schema_version SMALLINT UNSIGNED NOT NULL DEFAULT 2,
  index_status VARCHAR(24) NOT NULL DEFAULT 'active',
  last_reconciled_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (registry_id),
  UNIQUE KEY uq_vector_collection_name (collection_name),
  KEY ix_vector_registry_tenant (tenant_id, index_status),
  CONSTRAINT fk_vir_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_vir_dims CHECK (embedding_dimensions > 0),
  CONSTRAINT chk_vir_metric CHECK (distance_metric IN ('cosine')),
  CONSTRAINT chk_vir_status CHECK (index_status IN ('active','reindexing','deprecated'))
) ENGINE=InnoDB;

-- ============================================================================
-- SECTION 4: AGENT SAVITAR TRACES, PROPOSALS, TASKS, TEST DRIVES & MEMORY
-- ============================================================================

CREATE TABLE agent_runs (
  agent_run_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  run_uuid CHAR(36) NOT NULL,
  run_type VARCHAR(40) NOT NULL,
  run_status VARCHAR(24) NOT NULL DEFAULT 'queued',
  initiated_by VARCHAR(100) NOT NULL,
  initiated_by_user_id BIGINT UNSIGNED NULL,
  model_provider VARCHAR(80) NULL,
  model_name VARCHAR(120) NULL,
  candidate_count INT UNSIGNED NOT NULL DEFAULT 0,
  proposal_count INT UNSIGNED NOT NULL DEFAULT 0,
  prompt_tokens INT UNSIGNED NULL,
  completion_tokens INT UNSIGNED NULL,
  estimated_cost_usd DECIMAL(12,8) NULL,
  duration_ms INT UNSIGNED NULL,
  result_summary JSON NULL,
  error_code VARCHAR(80) NULL,
  error_summary VARCHAR(500) NULL,
  started_at DATETIME(3) NULL,
  completed_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (agent_run_id),
  UNIQUE KEY uq_agent_run_uuid (run_uuid),
  KEY ix_agent_run_tenant_status_time (tenant_id, run_status, created_at),
  CONSTRAINT fk_agent_run_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_agent_run_initiator FOREIGN KEY (initiated_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT chk_run_cost CHECK (estimated_cost_usd IS NULL OR estimated_cost_usd >= 0),
  CONSTRAINT chk_run_timing CHECK (completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at)
) ENGINE=InnoDB;

CREATE TABLE agent_run_events (
  agent_run_event_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  agent_run_id BIGINT UNSIGNED NOT NULL,
  event_sequence INT UNSIGNED NOT NULL,
  event_type VARCHAR(32) NOT NULL,
  component_name VARCHAR(120) NOT NULL,
  event_status VARCHAR(24) NOT NULL,
  input_summary JSON NULL,
  output_summary JSON NULL,
  duration_ms INT UNSIGNED NULL,
  prompt_tokens INT UNSIGNED NULL,
  completion_tokens INT UNSIGNED NULL,
  error_code VARCHAR(80) NULL,
  error_summary VARCHAR(500) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (agent_run_event_id),
  UNIQUE KEY uq_run_event_sequence (agent_run_id, event_sequence),
  KEY ix_event_type_time (event_type, created_at),
  CONSTRAINT fk_run_event_run FOREIGN KEY (agent_run_id)
    REFERENCES agent_runs(agent_run_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE test_drive_slots (
  test_drive_slot_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  slot_code VARCHAR(40) NOT NULL,
  location_id BIGINT UNSIGNED NOT NULL,
  starts_at_utc DATETIME(3) NOT NULL,
  ends_at_utc DATETIME(3) NOT NULL,
  turnaround_buffer_minutes SMALLINT UNSIGNED NOT NULL DEFAULT 15,
  slot_status VARCHAR(16) NOT NULL DEFAULT 'open',
  closure_reason VARCHAR(300) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (test_drive_slot_id),
  UNIQUE KEY uq_tenant_slot_code (tenant_id, slot_code),
  UNIQUE KEY uq_tenant_slot_pair (tenant_id, test_drive_slot_id),
  UNIQUE KEY uq_location_slot_start (location_id, starts_at_utc),
  KEY ix_slot_schedule (tenant_id, location_id, starts_at_utc, slot_status),
  CONSTRAINT fk_slot_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_slot_location FOREIGN KEY (location_id)
    REFERENCES retail_locations(location_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_slot_window CHECK (ends_at_utc > starts_at_utc),
  CONSTRAINT chk_slot_buffer CHECK (turnaround_buffer_minutes <= 120),
  CONSTRAINT chk_slot_status CHECK (slot_status IN ('open','closed'))
) ENGINE=InnoDB;

CREATE TABLE action_proposals (
  action_proposal_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  proposal_uuid CHAR(36) NOT NULL,
  agent_run_id BIGINT UNSIGNED NOT NULL,
  lead_id BIGINT UNSIGNED NOT NULL,
  action_type VARCHAR(32) NOT NULL,
  proposed_task_type VARCHAR(40) NULL,
  title VARCHAR(200) NOT NULL,
  task_instructions TEXT NULL,
  suggested_channel VARCHAR(24) NOT NULL DEFAULT 'unknown',
  proposed_template_code VARCHAR(64) NULL,
  proposed_payload_json JSON NULL,
  draft_message TEXT NULL,
  proposed_assignee_team_member_id BIGINT UNSIGNED NULL,
  proposed_due_at DATETIME(3) NULL,
  proposed_listing_id BIGINT UNSIGNED NULL,
  proposed_salesperson_team_member_id BIGINT UNSIGNED NULL,
  proposed_test_drive_slot_id BIGINT UNSIGNED NULL,
  test_drive_intent_activity_id BIGINT UNSIGNED NULL,
  priority VARCHAR(16) NOT NULL DEFAULT 'normal',
  evidence_refs JSON NULL,
  policy_citations JSON NULL,
  proposal_status VARCHAR(16) NOT NULL DEFAULT 'pending',
  idempotency_key VARCHAR(128) NOT NULL,
  expires_at DATETIME(3) NOT NULL,
  decision_at DATETIME(3) NULL,
  decided_by VARCHAR(100) NULL,
  decided_by_user_id BIGINT UNSIGNED NULL,
  decision_note VARCHAR(500) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (action_proposal_id),
  UNIQUE KEY uq_action_proposal_uuid (proposal_uuid),
  UNIQUE KEY uq_tenant_proposal_idempotency (tenant_id, idempotency_key),
  KEY ix_proposal_review_queue (tenant_id, proposal_status, priority, created_at),
  KEY ix_proposal_lead_status (tenant_id, lead_id, proposal_status),
  CONSTRAINT fk_proposal_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_proposal_run FOREIGN KEY (agent_run_id)
    REFERENCES agent_runs(agent_run_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_proposal_lead FOREIGN KEY (tenant_id, lead_id)
    REFERENCES sales_leads(tenant_id, lead_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_proposal_assignee FOREIGN KEY (tenant_id, proposed_assignee_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_proposal_listing FOREIGN KEY (tenant_id, proposed_listing_id)
    REFERENCES vehicle_listings(tenant_id, listing_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_proposal_salesperson FOREIGN KEY (tenant_id, proposed_salesperson_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_proposal_slot FOREIGN KEY (tenant_id, proposed_test_drive_slot_id)
    REFERENCES test_drive_slots(tenant_id, test_drive_slot_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_proposal_intent_activity FOREIGN KEY (test_drive_intent_activity_id)
    REFERENCES lead_activities(lead_activity_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_proposal_decided_by_user FOREIGN KEY (decided_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT chk_proposal_expiry CHECK (expires_at > created_at),
  CONSTRAINT chk_proposal_decision CHECK (
    (proposal_status = 'pending' AND decision_at IS NULL AND decided_by IS NULL AND decided_by_user_id IS NULL) OR
    (proposal_status IN ('approved','rejected') AND decision_at IS NOT NULL AND decided_by IS NOT NULL AND decided_by_user_id IS NOT NULL) OR
    (proposal_status IN ('expired','stale') AND decision_at IS NOT NULL AND decided_by IS NOT NULL)
  ),
  CONSTRAINT chk_proposal_status CHECK (proposal_status IN ('pending','approved','rejected','expired','stale')),
  CONSTRAINT chk_proposal_action CHECK (action_type IN ('create_follow_up_task','book_test_drive','send_communication'))
) ENGINE=InnoDB;

CREATE TABLE test_drive_bookings (
  test_drive_booking_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  booking_code VARCHAR(32) NOT NULL,
  location_id BIGINT UNSIGNED NOT NULL,
  lead_id BIGINT UNSIGNED NOT NULL,
  listing_id BIGINT UNSIGNED NOT NULL,
  assigned_team_member_id BIGINT UNSIGNED NOT NULL,
  test_drive_slot_id BIGINT UNSIGNED NOT NULL,
  source_proposal_id BIGINT UNSIGNED NULL,
  rescheduled_from_booking_id BIGINT UNSIGNED NULL,
  booking_origin VARCHAR(32) NOT NULL,
  booking_status VARCHAR(24) NOT NULL DEFAULT 'scheduled',
  customer_confirmation_status VARCHAR(24) NOT NULL DEFAULT 'not_recorded',
  checked_out_at_utc DATETIME(3) NULL,
  actual_return_at_utc DATETIME(3) NULL,
  completion_outcome VARCHAR(32) NULL,
  outcome_note VARCHAR(1000) NULL,
  completed_at_utc DATETIME(3) NULL,
  cancelled_at_utc DATETIME(3) NULL,
  cancellation_reason VARCHAR(500) NULL,
  no_show_at_utc DATETIME(3) NULL,
  idempotency_key VARCHAR(128) NOT NULL,
  active_vehicle_slot_key VARCHAR(100) GENERATED ALWAYS AS
    (CASE WHEN booking_status IN ('scheduled','checked_out') THEN CONCAT(listing_id, ':', test_drive_slot_id) ELSE NULL END) STORED,
  active_staff_slot_key VARCHAR(100) GENERATED ALWAYS AS
    (CASE WHEN booking_status IN ('scheduled','checked_out') THEN CONCAT(assigned_team_member_id, ':', test_drive_slot_id) ELSE NULL END) STORED,
  checked_out_vehicle_key BIGINT UNSIGNED GENERATED ALWAYS AS
    (CASE WHEN booking_status = 'checked_out' THEN listing_id ELSE NULL END) STORED,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (test_drive_booking_id),
  UNIQUE KEY uq_tenant_booking_code (tenant_id, booking_code),
  UNIQUE KEY uq_booking_source_proposal (source_proposal_id),
  UNIQUE KEY uq_tenant_booking_idempotency (tenant_id, idempotency_key),
  UNIQUE KEY uq_active_vehicle_slot (active_vehicle_slot_key),
  UNIQUE KEY uq_active_staff_slot (active_staff_slot_key),
  UNIQUE KEY uq_checked_out_vehicle (checked_out_vehicle_key),
  KEY ix_booking_schedule (tenant_id, location_id, test_drive_slot_id, booking_status),
  KEY ix_booking_lead (tenant_id, lead_id, created_at),
  KEY ix_booking_bi_status (tenant_id, booking_status, created_at),
  KEY ix_booking_rescheduled_from (rescheduled_from_booking_id),
  CONSTRAINT fk_booking_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_booking_location FOREIGN KEY (tenant_id, location_id)
    REFERENCES retail_locations(tenant_id, location_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_booking_lead FOREIGN KEY (tenant_id, lead_id)
    REFERENCES sales_leads(tenant_id, lead_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_booking_listing FOREIGN KEY (tenant_id, listing_id)
    REFERENCES vehicle_listings(tenant_id, listing_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_booking_staff FOREIGN KEY (tenant_id, assigned_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_booking_slot FOREIGN KEY (tenant_id, test_drive_slot_id)
    REFERENCES test_drive_slots(tenant_id, test_drive_slot_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_booking_proposal FOREIGN KEY (source_proposal_id)
    REFERENCES action_proposals(action_proposal_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_booking_rescheduled_from FOREIGN KEY (rescheduled_from_booking_id)
    REFERENCES test_drive_bookings(test_drive_booking_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_booking_checked_out CHECK (booking_status <> 'checked_out' OR checked_out_at_utc IS NOT NULL),
  CONSTRAINT chk_booking_returned CHECK (booking_status <> 'returned' OR actual_return_at_utc IS NOT NULL),
  CONSTRAINT chk_booking_return CHECK (actual_return_at_utc IS NULL OR checked_out_at_utc IS NOT NULL),
  CONSTRAINT chk_booking_return_time CHECK (actual_return_at_utc IS NULL OR actual_return_at_utc >= checked_out_at_utc),
  CONSTRAINT chk_booking_completed CHECK (booking_status <> 'completed' OR (completed_at_utc IS NOT NULL AND (checked_out_at_utc IS NULL OR actual_return_at_utc IS NOT NULL))),
  CONSTRAINT chk_booking_cancelled CHECK (booking_status <> 'cancelled' OR cancelled_at_utc IS NOT NULL),
  CONSTRAINT chk_booking_no_show CHECK (booking_status <> 'no_show' OR no_show_at_utc IS NOT NULL),
  CONSTRAINT chk_booking_status CHECK (booking_status IN ('scheduled','checked_out','returned','completed','cancelled','no_show')),
  CONSTRAINT chk_booking_confirmation CHECK (customer_confirmation_status IN ('not_recorded','confirmed','declined')),
  CONSTRAINT chk_booking_origin CHECK (booking_origin IN ('operator','approved_agent_proposal'))
) ENGINE=InnoDB;

CREATE TABLE follow_up_tasks (
  follow_up_task_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  task_code VARCHAR(32) NOT NULL,
  lead_id BIGINT UNSIGNED NOT NULL,
  assigned_team_member_id BIGINT UNSIGNED NULL,
  source_proposal_id BIGINT UNSIGNED NULL,
  task_type VARCHAR(40) NOT NULL,
  channel VARCHAR(24) NOT NULL DEFAULT 'unknown',
  title VARCHAR(200) NOT NULL,
  task_instructions TEXT NOT NULL,
  draft_message TEXT NULL,
  priority VARCHAR(16) NOT NULL DEFAULT 'normal',
  task_status VARCHAR(24) NOT NULL DEFAULT 'open',
  due_at DATETIME(3) NOT NULL,
  created_origin VARCHAR(32) NOT NULL,
  idempotency_key VARCHAR(128) NULL,
  completion_note VARCHAR(1000) NULL,
  completed_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (follow_up_task_id),
  UNIQUE KEY uq_tenant_task_code (tenant_id, task_code),
  UNIQUE KEY uq_task_source_proposal (source_proposal_id),
  UNIQUE KEY uq_tenant_task_idempotency (tenant_id, idempotency_key),
  KEY ix_task_queue (tenant_id, task_status, due_at, priority),
  KEY ix_task_lead_status (tenant_id, lead_id, task_status, task_type),
  KEY ix_task_assignee_queue (tenant_id, assigned_team_member_id, task_status, due_at),
  CONSTRAINT fk_task_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_task_lead FOREIGN KEY (tenant_id, lead_id)
    REFERENCES sales_leads(tenant_id, lead_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_task_assignee FOREIGN KEY (tenant_id, assigned_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_task_proposal FOREIGN KEY (source_proposal_id)
    REFERENCES action_proposals(action_proposal_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_task_completion CHECK (
    (task_status = 'completed' AND completed_at IS NOT NULL) OR
    (task_status <> 'completed' AND completed_at IS NULL)
  ),
  CONSTRAINT chk_task_status CHECK (task_status IN ('open','in_progress','completed','cancelled')),
  CONSTRAINT chk_task_origin CHECK (created_origin IN ('operator','approved_agent_proposal'))
) ENGINE=InnoDB;

CREATE TABLE savitar_sessions (
  savitar_session_id CHAR(36) NOT NULL,
  tenant_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  selected_entity_type VARCHAR(40) NULL,
  selected_entity_id BIGINT UNSIGNED NULL,
  active_run_uuid CHAR(36) NULL,
  pending_proposal_id BIGINT UNSIGNED NULL,
  context_json JSON NULL,
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (savitar_session_id),
  KEY ix_sav_sess_owner (tenant_id, user_id, updated_at),
  CONSTRAINT fk_ss_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_ss_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_ss_pending_proposal FOREIGN KEY (pending_proposal_id)
    REFERENCES action_proposals(action_proposal_id) ON DELETE SET NULL ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE savitar_memory_entries (
  memory_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NULL,
  scope_owner_key BIGINT UNSIGNED GENERATED ALWAYS AS (COALESCE(user_id, 0)) STORED,
  memory_scope VARCHAR(16) NOT NULL,
  memory_key VARCHAR(100) NOT NULL,
  memory_value JSON NOT NULL,
  is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
  updated_by_user_id BIGINT UNSIGNED NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (memory_id),
  UNIQUE KEY uq_mem_scope_owner_key (tenant_id, scope_owner_key, memory_scope, memory_key),
  KEY ix_mem_lookup (tenant_id, memory_scope, is_deleted),
  CONSTRAINT fk_mem_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_mem_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT chk_mem_scope CHECK (memory_scope IN ('session','business'))
) ENGINE=InnoDB;

-- ============================================================================
-- SECTION 5: CUSTOMER PORTAL, CONTROLLED COMMUNICATIONS & AUDIT LOGS
-- ============================================================================

CREATE TABLE customer_saved_vehicles (
  tenant_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  listing_id BIGINT UNSIGNED NOT NULL,
  saved_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (tenant_id, user_id, listing_id),
  CONSTRAINT fk_csv_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_csv_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_csv_listing FOREIGN KEY (listing_id)
    REFERENCES vehicle_listings(listing_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE customer_documents (
  document_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  prospect_id BIGINT UNSIGNED NOT NULL,
  document_type VARCHAR(40) NOT NULL,
  original_filename VARCHAR(180) NOT NULL,
  storage_key VARCHAR(255) NOT NULL,
  mime_type VARCHAR(80) NOT NULL,
  size_bytes INT UNSIGNED NOT NULL,
  content_sha256 CHAR(64) NOT NULL,
  verification_status VARCHAR(24) NOT NULL DEFAULT 'pending_review',
  verified_by_user_id BIGINT UNSIGNED NULL,
  verified_at DATETIME(3) NULL,
  rejection_reason VARCHAR(300) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (document_id),
  UNIQUE KEY uq_cdoc_storage_key (storage_key),
  KEY ix_cdoc_owner (tenant_id, user_id, verification_status),
  CONSTRAINT fk_cdoc_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_cdoc_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_cdoc_prospect FOREIGN KEY (prospect_id)
    REFERENCES prospects(prospect_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_cdoc_verifier FOREIGN KEY (verified_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT chk_cdoc_status CHECK (verification_status IN ('pending_review','verified','rejected','expired'))
) ENGINE=InnoDB;

CREATE TABLE support_conversations (
  conversation_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  customer_user_id BIGINT UNSIGNED NOT NULL,
  subject VARCHAR(200) NOT NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'open',
  escalated_to_admin BOOLEAN NOT NULL DEFAULT FALSE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (conversation_id),
  KEY ix_sc_tenant_status (tenant_id, status, escalated_to_admin),
  KEY ix_sc_customer (tenant_id, customer_user_id),
  CONSTRAINT fk_sc_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_sc_user FOREIGN KEY (customer_user_id)
    REFERENCES user_accounts(user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_sc_status CHECK (status IN ('open','awaiting_customer','escalated','resolved','closed'))
) ENGINE=InnoDB;

CREATE TABLE support_messages (
  message_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  conversation_id BIGINT UNSIGNED NOT NULL,
  sender_type VARCHAR(16) NOT NULL,
  sender_id VARCHAR(64) NOT NULL,
  body_text TEXT NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (message_id),
  KEY ix_sm_conv (tenant_id, conversation_id, created_at),
  CONSTRAINT fk_sm_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_sm_conv FOREIGN KEY (conversation_id)
    REFERENCES support_conversations(conversation_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT chk_sm_sender CHECK (sender_type IN ('customer','human_staff','ai_agent','system'))
) ENGINE=InnoDB;

CREATE TABLE communication_templates (
  template_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  template_code VARCHAR(64) NOT NULL,
  channel VARCHAR(24) NOT NULL,
  subject_template VARCHAR(200) NULL,
  body_template TEXT NOT NULL,
  required_variables JSON NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (template_id),
  UNIQUE KEY uq_ct_tenant_code_channel (tenant_id, template_code, channel),
  CONSTRAINT fk_ct_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_ct_channel CHECK (channel IN ('whatsapp_business','email','sms','in_app'))
) ENGINE=InnoDB;

CREATE TABLE communication_opt_outs (
  opt_out_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  prospect_id BIGINT UNSIGNED NOT NULL,
  channel VARCHAR(24) NOT NULL,
  reason VARCHAR(200) NULL,
  opted_out_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (opt_out_id),
  UNIQUE KEY uq_optout_prospect_channel (tenant_id, prospect_id, channel),
  CONSTRAINT fk_oo_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_oo_prospect FOREIGN KEY (prospect_id)
    REFERENCES prospects(prospect_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT chk_oo_channel CHECK (channel IN ('whatsapp_business','email','sms','in_app','all'))
) ENGINE=InnoDB;

CREATE TABLE communication_messages (
  comm_message_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  prospect_id BIGINT UNSIGNED NOT NULL,
  lead_id BIGINT UNSIGNED NULL,
  source_proposal_id BIGINT UNSIGNED NULL,
  channel VARCHAR(24) NOT NULL,
  recipient_handle VARCHAR(255) NULL,
  template_code VARCHAR(64) NULL,
  provider_name VARCHAR(48) NOT NULL,
  provider_message_id VARCHAR(128) NULL,
  idempotency_key VARCHAR(128) NOT NULL,
  delivery_status VARCHAR(24) NOT NULL DEFAULT 'queued',
  retry_count SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  error_code VARCHAR(64) NULL,
  escalated BOOLEAN NOT NULL DEFAULT FALSE,
  actor_type VARCHAR(16) NOT NULL,
  actor_id VARCHAR(64) NOT NULL,
  sent_at DATETIME(3) NULL,
  delivered_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (comm_message_id),
  UNIQUE KEY uq_cm_idempotency (tenant_id, idempotency_key),
  UNIQUE KEY uq_comm_source_proposal (source_proposal_id),
  KEY ix_cm_status (tenant_id, delivery_status, created_at),
  KEY ix_cm_prospect (tenant_id, prospect_id, created_at),
  CONSTRAINT fk_cm_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_cm_prospect FOREIGN KEY (prospect_id)
    REFERENCES prospects(prospect_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_cm_lead FOREIGN KEY (lead_id)
    REFERENCES sales_leads(lead_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT fk_cm_source_proposal FOREIGN KEY (source_proposal_id)
    REFERENCES action_proposals(action_proposal_id) ON DELETE SET NULL ON UPDATE RESTRICT,
  CONSTRAINT chk_cm_channel CHECK (channel IN ('whatsapp_business','email','sms','in_app')),
  CONSTRAINT chk_cm_status CHECK (delivery_status IN ('queued','sent','delivered','failed','blocked_consent','blocked_opt_out','escalated')),
  CONSTRAINT chk_cm_actor CHECK (actor_type IN ('human','ai_agent','system'))
) ENGINE=InnoDB;

CREATE TABLE notifications (
  notification_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  category VARCHAR(40) NOT NULL,
  title VARCHAR(160) NOT NULL,
  body VARCHAR(500) NOT NULL,
  entity_type VARCHAR(40) NULL,
  entity_id BIGINT UNSIGNED NULL,
  is_read BOOLEAN NOT NULL DEFAULT FALSE,
  read_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (notification_id),
  KEY ix_notif_user_unread (tenant_id, user_id, is_read, created_at),
  CONSTRAINT fk_notif_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_notif_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE audit_logs (
  audit_log_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NULL,
  agent_run_id BIGINT UNSIGNED NULL,
  actor_type VARCHAR(16) NOT NULL,
  actor_label VARCHAR(100) NOT NULL,
  actor_id VARCHAR(64) NULL,
  requesting_user_id VARCHAR(64) NULL,
  acting_agent_id VARCHAR(64) NULL,
  action_name VARCHAR(120) NOT NULL,
  capability_name VARCHAR(80) NULL,
  target_type VARCHAR(80) NOT NULL,
  target_id BIGINT UNSIGNED NULL,
  action_outcome VARCHAR(16) NOT NULL,
  validation_result VARCHAR(32) NULL,
  approval_ref VARCHAR(64) NULL,
  before_state JSON NULL,
  after_state JSON NULL,
  correlation_uuid CHAR(36) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (audit_log_id),
  KEY ix_audit_tenant_created (tenant_id, created_at),
  KEY ix_audit_tenant_actor_time (tenant_id, actor_type, created_at),
  KEY ix_audit_target (target_type, target_id, created_at),
  KEY ix_audit_run (agent_run_id, created_at),
  KEY ix_audit_correlation (correlation_uuid),
  CONSTRAINT fk_audit_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_audit_run FOREIGN KEY (agent_run_id)
    REFERENCES agent_runs(agent_run_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_audit_actor_type CHECK (actor_type IN ('human','ai_agent','system','operator'))
) ENGINE=InnoDB;
