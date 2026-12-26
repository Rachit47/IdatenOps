-- Migration 003: Policy audience/visibility, chunk provenance, vector index registry,
--                customer-portal listing publish control, booking reschedule link,
--                audit actor check, and NULL-safe uniqueness helpers.
-- Status: PROPOSED / UNAPPLIED — Requires Migrations 001 & 002 and explicit user approval.
-- Target: MySQL 8.0.19+ (InnoDB, utf8mb4_0900_ai_ci)
-- NOTE: Strictly additive and non-destructive. Does NOT drop tables, truncate, or delete data.
--       Tenant-scoped composite unique keys and NOT NULL tightening on legacy business tables
--       must run ONLY after tenant_id backfill verification (see docs/MIGRATION_PROPOSAL.md).

-- 1. Authoritative policy audience/visibility so Customer-Facing AI can NEVER retrieve internal SOPs.
ALTER TABLE policy_documents
  ADD COLUMN audience VARCHAR(24) NOT NULL DEFAULT 'internal' AFTER status,
  ADD KEY ix_policy_tenant_audience_status (tenant_id, audience, status, effective_from, effective_to),
  ADD CONSTRAINT chk_policy_audience CHECK (audience IN ('internal','customer_public','both'));

-- 2. Authoritative chunk page provenance and embedding metadata in MySQL (prevents loss on re-index).
ALTER TABLE policy_chunks
  ADD COLUMN page_start INT UNSIGNED NULL AFTER section_title,
  ADD COLUMN page_end INT UNSIGNED NULL AFTER page_start,
  ADD COLUMN embedding_model VARCHAR(120) NULL AFTER vector_record_id,
  ADD COLUMN embedding_dimensions SMALLINT UNSIGNED NULL AFTER embedding_model,
  ADD CONSTRAINT chk_policy_chunk_pages CHECK (
    (page_start IS NULL AND page_end IS NULL) OR
    (page_start IS NOT NULL AND page_end IS NOT NULL AND page_start >= 1 AND page_end >= page_start)
  ),
  ADD CONSTRAINT chk_policy_chunk_dims CHECK (
    embedding_dimensions IS NULL OR embedding_dimensions > 0
  );

-- 3. Vector index registry: prevents silent embedding model/dimension drift across Chroma collections.
CREATE TABLE IF NOT EXISTS vector_index_registry (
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

-- 4. Explicit customer-portal publication control on vehicle listings (default FALSE: safe draft-first).
ALTER TABLE vehicle_listings
  ADD COLUMN is_published BOOLEAN NOT NULL DEFAULT FALSE AFTER listing_status,
  ADD COLUMN public_summary VARCHAR(600) NULL AFTER is_published,
  ADD KEY ix_listing_public_browse (tenant_id, is_published, listing_status);

-- 5. Reschedule provenance link on test-drive bookings.
ALTER TABLE test_drive_bookings
  ADD COLUMN rescheduled_from_booking_id BIGINT UNSIGNED NULL AFTER source_proposal_id,
  ADD KEY ix_booking_rescheduled_from (rescheduled_from_booking_id),
  ADD CONSTRAINT fk_booking_rescheduled_from FOREIGN KEY (rescheduled_from_booking_id)
    REFERENCES test_drive_bookings(test_drive_booking_id) ON DELETE RESTRICT ON UPDATE RESTRICT;

-- 6. Strict actor-type check on audit_logs (human | ai_agent | system | legacy operator).
ALTER TABLE audit_logs
  ADD CONSTRAINT chk_audit_actor_type CHECK (actor_type IN ('human','ai_agent','system','operator'));

-- 7. MySQL 8 NULL-safe uniqueness guards for business-scope memory (user_id NULL)
--    and global system permission sets (tenant_id NULL).
ALTER TABLE savitar_memory_entries
  ADD COLUMN scope_owner_key BIGINT UNSIGNED GENERATED ALWAYS AS (COALESCE(user_id, 0)) STORED AFTER user_id,
  ADD UNIQUE KEY uq_mem_scope_owner_key (tenant_id, scope_owner_key, memory_scope, memory_key);

ALTER TABLE permission_sets
  ADD COLUMN tenant_scope_key BIGINT UNSIGNED GENERATED ALWAYS AS (COALESCE(tenant_id, 0)) STORED AFTER tenant_id,
  ADD UNIQUE KEY uq_perm_set_scope_code (tenant_scope_key, set_code);

-- 8. Verified user FKs on legacy actor columns and missing nullable child FKs.
ALTER TABLE agent_runs
  ADD COLUMN initiated_by_user_id BIGINT UNSIGNED NULL AFTER initiated_by,
  ADD CONSTRAINT fk_agent_run_initiator FOREIGN KEY (initiated_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE action_proposals
  ADD COLUMN decided_by_user_id BIGINT UNSIGNED NULL AFTER decided_by,
  ADD CONSTRAINT fk_proposal_decided_by_user FOREIGN KEY (decided_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE lead_notes
  ADD CONSTRAINT fk_ln_author_user FOREIGN KEY (author_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE policy_ingestion_jobs
  ADD CONSTRAINT fk_pij_policy_doc FOREIGN KEY (policy_document_id)
    REFERENCES policy_documents(policy_document_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE customer_documents
  ADD CONSTRAINT fk_cdoc_verifier FOREIGN KEY (verified_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE communication_messages
  ADD CONSTRAINT fk_cm_lead FOREIGN KEY (lead_id)
    REFERENCES sales_leads(lead_id) ON DELETE SET NULL ON UPDATE RESTRICT;
