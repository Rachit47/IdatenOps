-- Rollback for Migration 001 (MySQL 8.0.19+)
-- Status: PROPOSED / UNAPPLIED — Test against a disposable copy before using on real data.

ALTER TABLE audit_logs
  DROP INDEX ix_audit_tenant_created,
  DROP COLUMN approval_ref,
  DROP COLUMN validation_result,
  DROP COLUMN capability_name,
  DROP COLUMN acting_agent_id,
  DROP COLUMN requesting_user_id,
  DROP COLUMN actor_id,
  DROP COLUMN tenant_id;

ALTER TABLE follow_up_tasks DROP INDEX ix_task_tenant_status, DROP COLUMN tenant_id;
ALTER TABLE test_drive_bookings DROP INDEX ix_booking_tenant_status, DROP COLUMN tenant_id;
ALTER TABLE action_proposals DROP INDEX ix_proposal_tenant_status, DROP COLUMN tenant_id;
ALTER TABLE test_drive_slots DROP INDEX ix_slot_tenant, DROP COLUMN tenant_id;
ALTER TABLE agent_runs DROP INDEX ix_agent_run_tenant, DROP COLUMN tenant_id;
ALTER TABLE policy_documents DROP INDEX ix_policy_tenant_status, DROP COLUMN tenant_id;
ALTER TABLE lead_activities DROP INDEX ix_activity_tenant, DROP COLUMN tenant_id;
ALTER TABLE sales_leads DROP INDEX ix_lead_tenant_stage, DROP COLUMN tenant_id;
ALTER TABLE prospects DROP INDEX ix_prospect_tenant, DROP COLUMN tenant_id;
ALTER TABLE vehicle_listings DROP INDEX ix_listing_tenant_status, DROP COLUMN tenant_id;
ALTER TABLE team_members DROP INDEX ix_member_tenant, DROP COLUMN tenant_id;
ALTER TABLE retail_locations DROP INDEX ix_location_tenant, DROP COLUMN tenant_id;

DROP TABLE IF EXISTS workflow_controls;
DROP TABLE IF EXISTS ai_agent_identities;
DROP TABLE IF EXISTS password_reset_tokens;
DROP TABLE IF EXISTS user_invitations;
DROP TABLE IF EXISTS user_sessions;
DROP TABLE IF EXISTS user_location_assignments;
DROP TABLE IF EXISTS team_assignments;
DROP TABLE IF EXISTS teams;
DROP TABLE IF EXISTS user_permission_grants;
DROP TABLE IF EXISTS user_permission_sets;
DROP TABLE IF EXISTS permission_set_grants;
DROP TABLE IF EXISTS permission_sets;
DROP TABLE IF EXISTS user_accounts;
DROP TABLE IF EXISTS tenant_settings;
DROP TABLE IF EXISTS tenants;
