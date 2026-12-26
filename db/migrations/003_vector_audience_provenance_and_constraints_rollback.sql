-- Rollback for Migration 003
-- Run ONLY in reverse order (003 rollback -> 002 rollback -> 001 rollback) on approved target DB.

ALTER TABLE communication_messages
  DROP FOREIGN KEY fk_cm_lead;

ALTER TABLE customer_documents
  DROP FOREIGN KEY fk_cdoc_verifier;

ALTER TABLE policy_ingestion_jobs
  DROP FOREIGN KEY fk_pij_policy_doc;

ALTER TABLE lead_notes
  DROP FOREIGN KEY fk_ln_author_user;

ALTER TABLE action_proposals
  DROP FOREIGN KEY fk_proposal_decided_by_user,
  DROP COLUMN decided_by_user_id;

ALTER TABLE agent_runs
  DROP FOREIGN KEY fk_agent_run_initiator,
  DROP COLUMN initiated_by_user_id;

ALTER TABLE permission_sets
  DROP INDEX uq_perm_set_scope_code,
  DROP COLUMN tenant_scope_key;

ALTER TABLE savitar_memory_entries
  DROP INDEX uq_mem_scope_owner_key,
  DROP COLUMN scope_owner_key;

ALTER TABLE audit_logs
  DROP CHECK chk_audit_actor_type;

ALTER TABLE test_drive_bookings
  DROP FOREIGN KEY fk_booking_rescheduled_from,
  DROP INDEX ix_booking_rescheduled_from,
  DROP COLUMN rescheduled_from_booking_id;

ALTER TABLE vehicle_listings
  DROP INDEX ix_listing_public_browse,
  DROP COLUMN public_summary,
  DROP COLUMN is_published;

DROP TABLE IF EXISTS vector_index_registry;

ALTER TABLE policy_chunks
  DROP CHECK chk_policy_chunk_dims,
  DROP CHECK chk_policy_chunk_pages,
  DROP COLUMN embedding_dimensions,
  DROP COLUMN embedding_model,
  DROP COLUMN page_end,
  DROP COLUMN page_start;

ALTER TABLE policy_documents
  DROP CHECK chk_policy_audience,
  DROP INDEX ix_policy_tenant_audience_status,
  DROP COLUMN audience;
