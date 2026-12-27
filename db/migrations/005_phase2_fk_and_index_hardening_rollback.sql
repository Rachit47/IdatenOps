-- =============================================================================
-- Rollback for Migration 005: Phase 2 FK Integrity & Hot-Query Indexes
-- =============================================================================

DROP INDEX ix_savitar_memory_user ON savitar_memory_entries;
DROP INDEX ix_saved_vehicles_listing ON customer_saved_vehicles;
DROP INDEX ix_invitations_tenant_expiry ON user_invitations;
DROP INDEX ix_password_resets_expires ON password_reset_tokens;
DROP INDEX ix_sessions_tenant_expires ON user_sessions;
DROP INDEX ix_bookings_tenant_listing_status ON test_drive_bookings;
DROP INDEX ix_leads_tenant_primary_listing ON sales_leads;
DROP INDEX ix_proposals_status_expires ON action_proposals;

ALTER TABLE action_proposals
  DROP FOREIGN KEY fk_proposal_decided_by_user,
  ADD CONSTRAINT fk_proposal_decided_by_user FOREIGN KEY (decided_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;
