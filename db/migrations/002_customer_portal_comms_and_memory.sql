-- Migration 002: Customer portal, controlled comms, Savitar 2-level memory, ingestion tracking, BI indexes
-- Status: PROPOSED / UNAPPLIED — Requires Migration 001 and explicit user approval.
-- Target: MySQL 8.0.19+ (InnoDB, utf8mb4_0900_ai_ci)

CREATE TABLE IF NOT EXISTS lead_notes (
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
  CONSTRAINT chk_ln_author_type CHECK (author_type IN ('human','ai_agent','system'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS vehicle_media (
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
  CONSTRAINT chk_vm_type CHECK (media_type IN ('photo','inspection_report','document','video'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS customer_saved_vehicles (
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

CREATE TABLE IF NOT EXISTS customer_documents (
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
  CONSTRAINT chk_cdoc_status CHECK (verification_status IN ('pending_review','verified','rejected','expired'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS support_conversations (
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

CREATE TABLE IF NOT EXISTS support_messages (
  message_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  conversation_id BIGINT UNSIGNED NOT NULL,
  sender_type VARCHAR(16) NOT NULL,
  sender_id VARCHAR(64) NOT NULL,
  body_text TEXT NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (message_id),
  KEY ix_sm_conv (tenant_id, conversation_id, created_at),
  CONSTRAINT fk_sm_conv FOREIGN KEY (conversation_id)
    REFERENCES support_conversations(conversation_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT chk_sm_sender CHECK (sender_type IN ('customer','human_staff','ai_agent','system'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS communication_templates (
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

CREATE TABLE IF NOT EXISTS communication_opt_outs (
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

CREATE TABLE IF NOT EXISTS communication_messages (
  comm_message_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  prospect_id BIGINT UNSIGNED NOT NULL,
  lead_id BIGINT UNSIGNED NULL,
  channel VARCHAR(24) NOT NULL,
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
  KEY ix_cm_status (tenant_id, delivery_status, created_at),
  KEY ix_cm_prospect (tenant_id, prospect_id, created_at),
  CONSTRAINT fk_cm_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_cm_prospect FOREIGN KEY (prospect_id)
    REFERENCES prospects(prospect_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT chk_cm_channel CHECK (channel IN ('whatsapp_business','email','sms','in_app')),
  CONSTRAINT chk_cm_status CHECK (delivery_status IN ('queued','sent','delivered','failed','blocked_consent','blocked_opt_out','escalated')),
  CONSTRAINT chk_cm_actor CHECK (actor_type IN ('human','ai_agent','system'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS notifications (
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

CREATE TABLE IF NOT EXISTS savitar_sessions (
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
    REFERENCES user_accounts(user_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS savitar_memory_entries (
  memory_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NULL,
  memory_scope VARCHAR(16) NOT NULL,
  memory_key VARCHAR(100) NOT NULL,
  memory_value JSON NOT NULL,
  is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
  updated_by_user_id BIGINT UNSIGNED NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (memory_id),
  UNIQUE KEY uq_mem_scope_key (tenant_id, user_id, memory_scope, memory_key),
  KEY ix_mem_lookup (tenant_id, memory_scope, is_deleted),
  CONSTRAINT fk_mem_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT chk_mem_scope CHECK (memory_scope IN ('session','business'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS policy_ingestion_jobs (
  job_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tenant_id BIGINT UNSIGNED NULL,
  policy_document_id BIGINT UNSIGNED NULL,
  filename VARCHAR(200) NOT NULL,
  content_sha256 CHAR(64) NULL,
  job_status VARCHAR(24) NOT NULL DEFAULT 'queued',
  error_code VARCHAR(80) NULL,
  retry_count SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (job_id),
  KEY ix_pij_status (job_status, created_at),
  CONSTRAINT chk_pij_status CHECK (job_status IN ('queued','processing','succeeded','failed'))
) ENGINE=InnoDB;

-- BI & duplicate-detection helper indexes on existing tables
ALTER TABLE sales_leads ADD KEY ix_lead_bi_created (created_at, stage);
ALTER TABLE vehicle_listings ADD KEY ix_listing_ageing (listing_status, acquired_at);
ALTER TABLE test_drive_bookings ADD KEY ix_booking_bi_status (booking_status, created_at);
