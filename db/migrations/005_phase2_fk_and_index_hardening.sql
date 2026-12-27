-- =============================================================================
-- Migration 005: Phase 2 FK Integrity & Hot-Query Indexes (Non-Destructive)
-- Target: MySQL 8.0+
-- =============================================================================
-- Pre-flight check before enabling NOT NULL tenant_id in environments upgraded
-- from pre-001 snapshots (do NOT skip if any query returns > 0):
--   SELECT COUNT(*) FROM retail_locations    WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM team_members        WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM vehicle_listings    WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM prospects           WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM sales_leads         WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM lead_activities     WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM policy_documents    WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM agent_runs          WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM test_drive_slots    WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM action_proposals    WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM test_drive_bookings WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM follow_up_tasks     WHERE tenant_id IS NULL;
--   SELECT COUNT(*) FROM policy_ingestion_jobs WHERE tenant_id IS NULL;

-- 1. Resolve ON DELETE SET NULL vs chk_proposal_decision (Error 3819) conflict.
-- Approver accounts must be soft-deactivated (is_active = FALSE), not deleted.
ALTER TABLE action_proposals
  DROP FOREIGN KEY fk_proposal_decided_by_user,
  ADD CONSTRAINT fk_proposal_decided_by_user FOREIGN KEY (decided_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE RESTRICT ON UPDATE RESTRICT;

-- 2. Add missing composite/lookup indexes for hot queries and FK deletes.
CREATE INDEX ix_proposals_status_expires
  ON action_proposals (proposal_status, expires_at);

CREATE INDEX ix_leads_tenant_primary_listing
  ON sales_leads (tenant_id, primary_listing_id);

CREATE INDEX ix_bookings_tenant_listing_status
  ON test_drive_bookings (tenant_id, listing_id, booking_status);

CREATE INDEX ix_sessions_tenant_expires
  ON user_sessions (tenant_id, expires_at);

CREATE INDEX ix_password_resets_expires
  ON password_reset_tokens (expires_at);

CREATE INDEX ix_invitations_tenant_expiry
  ON user_invitations (tenant_id, expires_at, accepted_at);

CREATE INDEX ix_saved_vehicles_listing
  ON customer_saved_vehicles (listing_id);

CREATE INDEX ix_savitar_memory_user
  ON savitar_memory_entries (user_id);
