-- Rollback for Migration 004
-- Run in reverse order: 004 rollback -> 003 rollback -> 002 rollback -> 001 rollback.

ALTER TABLE policy_ingestion_jobs
  DROP INDEX ix_pij_tenant_status,
  ADD KEY ix_pij_status (job_status, created_at);

ALTER TABLE test_drive_bookings
  DROP INDEX ix_booking_bi_status,
  ADD KEY ix_booking_bi_status (booking_status, created_at);

ALTER TABLE vehicle_listings
  DROP INDEX ix_listing_ageing,
  ADD KEY ix_listing_ageing (listing_status, acquired_at);

ALTER TABLE sales_leads
  DROP INDEX ix_lead_bi_created,
  ADD KEY ix_lead_bi_created (created_at, stage);

ALTER TABLE support_messages DROP FOREIGN KEY fk_sm_tenant;

ALTER TABLE savitar_memory_entries
  ADD UNIQUE KEY uq_mem_scope_key (tenant_id, user_id, memory_scope, memory_key);
ALTER TABLE permission_sets
  ADD UNIQUE KEY uq_permission_set_tenant_code (tenant_id, set_code);

ALTER TABLE follow_up_tasks
  DROP FOREIGN KEY fk_task_lead,
  DROP FOREIGN KEY fk_task_assignee,
  ADD CONSTRAINT fk_task_lead FOREIGN KEY (lead_id) REFERENCES sales_leads(lead_id),
  ADD CONSTRAINT fk_task_assignee FOREIGN KEY (assigned_team_member_id) REFERENCES team_members(team_member_id);

ALTER TABLE test_drive_bookings
  DROP FOREIGN KEY fk_booking_location,
  DROP FOREIGN KEY fk_booking_lead,
  DROP FOREIGN KEY fk_booking_listing,
  DROP FOREIGN KEY fk_booking_staff,
  DROP FOREIGN KEY fk_booking_slot,
  ADD CONSTRAINT fk_booking_location FOREIGN KEY (location_id) REFERENCES retail_locations(location_id),
  ADD CONSTRAINT fk_booking_lead FOREIGN KEY (lead_id) REFERENCES sales_leads(lead_id),
  ADD CONSTRAINT fk_booking_listing FOREIGN KEY (listing_id) REFERENCES vehicle_listings(listing_id),
  ADD CONSTRAINT fk_booking_staff FOREIGN KEY (assigned_team_member_id) REFERENCES team_members(team_member_id),
  ADD CONSTRAINT fk_booking_slot FOREIGN KEY (test_drive_slot_id) REFERENCES test_drive_slots(test_drive_slot_id);

ALTER TABLE action_proposals
  DROP FOREIGN KEY fk_proposal_lead,
  DROP FOREIGN KEY fk_proposal_assignee,
  DROP FOREIGN KEY fk_proposal_listing,
  DROP FOREIGN KEY fk_proposal_salesperson,
  DROP FOREIGN KEY fk_proposal_slot,
  ADD CONSTRAINT fk_proposal_lead FOREIGN KEY (lead_id) REFERENCES sales_leads(lead_id),
  ADD CONSTRAINT fk_proposal_assignee FOREIGN KEY (proposed_assignee_team_member_id) REFERENCES team_members(team_member_id),
  ADD CONSTRAINT fk_proposal_listing FOREIGN KEY (proposed_listing_id) REFERENCES vehicle_listings(listing_id),
  ADD CONSTRAINT fk_proposal_salesperson FOREIGN KEY (proposed_salesperson_team_member_id) REFERENCES team_members(team_member_id),
  ADD CONSTRAINT fk_proposal_slot FOREIGN KEY (proposed_test_drive_slot_id) REFERENCES test_drive_slots(test_drive_slot_id);

ALTER TABLE sales_leads
  DROP FOREIGN KEY fk_lead_prospect,
  DROP FOREIGN KEY fk_lead_location,
  DROP FOREIGN KEY fk_lead_assignee,
  DROP FOREIGN KEY fk_lead_listing,
  ADD CONSTRAINT fk_lead_prospect FOREIGN KEY (prospect_id) REFERENCES prospects(prospect_id),
  ADD CONSTRAINT fk_lead_location FOREIGN KEY (location_id) REFERENCES retail_locations(location_id),
  ADD CONSTRAINT fk_lead_assignee FOREIGN KEY (assigned_team_member_id) REFERENCES team_members(team_member_id),
  ADD CONSTRAINT fk_lead_listing FOREIGN KEY (primary_listing_id) REFERENCES vehicle_listings(listing_id);

ALTER TABLE audit_logs DROP INDEX ix_audit_tenant_actor_time;
ALTER TABLE savitar_memory_entries DROP FOREIGN KEY fk_mem_user;
ALTER TABLE savitar_sessions DROP FOREIGN KEY fk_ss_pending_proposal;
ALTER TABLE vehicle_media DROP FOREIGN KEY fk_vm_uploader;
ALTER TABLE workflow_controls DROP FOREIGN KEY fk_wfc_updater;
ALTER TABLE tenant_settings DROP FOREIGN KEY fk_tenant_settings_updater;

ALTER TABLE test_drive_bookings
  DROP CHECK chk_booking_completed,
  DROP CHECK chk_booking_returned,
  DROP CHECK chk_booking_checked_out,
  DROP INDEX uq_checked_out_vehicle,
  DROP COLUMN checked_out_vehicle_key,
  ADD CONSTRAINT chk_booking_completed CHECK (booking_status <> 'completed' OR (completed_at_utc IS NOT NULL AND actual_return_at_utc IS NOT NULL));

ALTER TABLE action_proposals
  DROP CHECK chk_proposal_action,
  DROP CHECK chk_proposal_decision,
  DROP COLUMN proposed_payload_json,
  DROP COLUMN proposed_template_code,
  ADD CONSTRAINT chk_proposal_decision CHECK (
    (proposal_status = 'pending' AND decision_at IS NULL AND decided_by IS NULL) OR
    (proposal_status <> 'pending' AND decision_at IS NOT NULL AND decided_by IS NOT NULL)
  ),
  ADD CONSTRAINT chk_proposal_action CHECK (action_type IN ('create_follow_up_task','book_test_drive'));

ALTER TABLE communication_messages
  DROP FOREIGN KEY fk_cm_source_proposal,
  DROP INDEX uq_comm_source_proposal,
  DROP COLUMN recipient_handle,
  DROP COLUMN source_proposal_id;

ALTER TABLE test_drive_slots DROP INDEX uq_tenant_slot_pair;
ALTER TABLE sales_leads DROP INDEX uq_tenant_lead_pair;
ALTER TABLE vehicle_listings DROP INDEX uq_tenant_listing_pair;
ALTER TABLE team_members DROP INDEX uq_tenant_team_member_pair;
ALTER TABLE retail_locations DROP INDEX uq_tenant_location_pair;

ALTER TABLE vehicle_models
  DROP INDEX uq_vehicle_model_identity,
  DROP COLUMN transmission_key,
  DROP COLUMN fuel_type_key,
  DROP COLUMN model_year_key;

ALTER TABLE prospects
  DROP INDEX ix_prospect_tenant_phone,
  DROP INDEX ix_prospect_tenant_email,
  DROP INDEX uq_tenant_prospect_pair,
  DROP COLUMN phone_e164,
  DROP COLUMN email;

ALTER TABLE user_accounts
  DROP CHECK chk_user_single_entity_link,
  DROP INDEX uq_user_linked_prospect,
  DROP INDEX uq_user_linked_team_member,
  DROP INDEX uq_tenant_user_pair,
  DROP INDEX uq_user_tenant_email,
  DROP COLUMN phone_e164,
  DROP COLUMN tenant_scope_key,
  ADD UNIQUE KEY uq_user_email (email);
