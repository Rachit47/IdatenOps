-- Migration 004: Reconcile constraints, contacts, comms approval link,
--                double-checkout guard, and composite tenant-safe FKs.
-- Target: MySQL 8.0.19+ (InnoDB, utf8mb4_0900_ai_ci)
-- Run ONLY after Migrations 001 -> 002 -> 003 and verified tenant_id backfill (zero NULLs).

-- 1. Tenant-scoped user email, phone, and linked-identity hygiene.
ALTER TABLE user_accounts
  ADD COLUMN tenant_scope_key BIGINT UNSIGNED GENERATED ALWAYS AS (COALESCE(tenant_id, 0)) STORED AFTER tenant_id,
  ADD COLUMN phone_e164 VARCHAR(20) NULL AFTER email,
  DROP INDEX uq_user_email,
  ADD UNIQUE KEY uq_user_tenant_email (tenant_scope_key, email),
  ADD UNIQUE KEY uq_tenant_user_pair (tenant_id, user_id),
  ADD UNIQUE KEY uq_user_linked_team_member (linked_team_member_id),
  ADD UNIQUE KEY uq_user_linked_prospect (linked_prospect_id),
  ADD CONSTRAINT chk_user_single_entity_link CHECK (
    linked_team_member_id IS NULL OR linked_prospect_id IS NULL
  );

-- 2. Prospect contact details for official WhatsApp/SMS/Email delivery & duplicate checks.
ALTER TABLE prospects
  ADD COLUMN email VARCHAR(255) NULL AFTER display_name,
  ADD COLUMN phone_e164 VARCHAR(20) NULL AFTER email,
  ADD UNIQUE KEY uq_tenant_prospect_pair (tenant_id, prospect_id),
  ADD KEY ix_prospect_tenant_email (tenant_id, email),
  ADD KEY ix_prospect_tenant_phone (tenant_id, phone_e164);

-- 3. NULL-safe uniqueness on vehicle catalog.
ALTER TABLE vehicle_models
  ADD COLUMN model_year_key SMALLINT UNSIGNED GENERATED ALWAYS AS (COALESCE(model_year, 0)) STORED AFTER body_type,
  ADD COLUMN fuel_type_key VARCHAR(24) GENERATED ALWAYS AS (COALESCE(LOWER(fuel_type), '')) STORED AFTER model_year_key,
  ADD COLUMN transmission_key VARCHAR(24) GENERATED ALWAYS AS (COALESCE(LOWER(transmission), '')) STORED AFTER fuel_type_key,
  ADD UNIQUE KEY uq_vehicle_model_identity (make, model_name, variant, model_year_key, fuel_type_key, transmission_key);

-- 4. Parent (tenant_id, pk) unique pairs required for composite tenant-safe FKs.
ALTER TABLE retail_locations ADD UNIQUE KEY uq_tenant_location_pair (tenant_id, location_id);
ALTER TABLE team_members ADD UNIQUE KEY uq_tenant_team_member_pair (tenant_id, team_member_id);
ALTER TABLE vehicle_listings ADD UNIQUE KEY uq_tenant_listing_pair (tenant_id, listing_id);
ALTER TABLE sales_leads ADD UNIQUE KEY uq_tenant_lead_pair (tenant_id, lead_id);
ALTER TABLE test_drive_slots ADD UNIQUE KEY uq_tenant_slot_pair (tenant_id, test_drive_slot_id);

-- 5. Communications approval link & recipient handle persistence.
ALTER TABLE communication_messages
  ADD COLUMN source_proposal_id BIGINT UNSIGNED NULL AFTER lead_id,
  ADD COLUMN recipient_handle VARCHAR(255) NULL AFTER channel,
  ADD UNIQUE KEY uq_comm_source_proposal (source_proposal_id),
  ADD CONSTRAINT fk_cm_source_proposal FOREIGN KEY (source_proposal_id)
    REFERENCES action_proposals(action_proposal_id) ON DELETE SET NULL ON UPDATE RESTRICT;

-- 6. Expand action_proposals for send_communication & tighten human decision CHECK.
ALTER TABLE action_proposals
  ADD COLUMN proposed_template_code VARCHAR(64) NULL AFTER suggested_channel,
  ADD COLUMN proposed_payload_json JSON NULL AFTER proposed_template_code,
  DROP CHECK chk_proposal_decision,
  DROP CHECK chk_proposal_action,
  ADD CONSTRAINT chk_proposal_decision CHECK (
    (proposal_status = 'pending' AND decision_at IS NULL AND decided_by IS NULL AND decided_by_user_id IS NULL) OR
    (proposal_status IN ('approved','rejected') AND decision_at IS NOT NULL AND decided_by IS NOT NULL AND decided_by_user_id IS NOT NULL) OR
    (proposal_status IN ('expired','stale') AND decision_at IS NOT NULL AND decided_by IS NOT NULL)
  ),
  ADD CONSTRAINT chk_proposal_action CHECK (action_type IN ('create_follow_up_task','book_test_drive','send_communication'));

-- 7. Physical double-checkout guard & aligned booking timestamp CHECKs.
ALTER TABLE test_drive_bookings
  ADD COLUMN checked_out_vehicle_key BIGINT UNSIGNED GENERATED ALWAYS AS
    (CASE WHEN booking_status = 'checked_out' THEN listing_id ELSE NULL END) STORED AFTER active_staff_slot_key,
  ADD UNIQUE KEY uq_checked_out_vehicle (checked_out_vehicle_key),
  DROP CHECK chk_booking_completed,
  ADD CONSTRAINT chk_booking_checked_out CHECK (booking_status <> 'checked_out' OR checked_out_at_utc IS NOT NULL),
  ADD CONSTRAINT chk_booking_returned CHECK (booking_status <> 'returned' OR actual_return_at_utc IS NOT NULL),
  ADD CONSTRAINT chk_booking_completed CHECK (booking_status <> 'completed' OR (completed_at_utc IS NOT NULL AND (checked_out_at_utc IS NULL OR actual_return_at_utc IS NOT NULL)));

-- 8. Missing operational user/proposal FKs & composite audit actor index.
ALTER TABLE tenant_settings
  ADD CONSTRAINT fk_tenant_settings_updater FOREIGN KEY (updated_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE workflow_controls
  ADD CONSTRAINT fk_wfc_updater FOREIGN KEY (updated_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE vehicle_media
  ADD CONSTRAINT fk_vm_uploader FOREIGN KEY (uploaded_by_user_id)
    REFERENCES user_accounts(user_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE savitar_sessions
  ADD CONSTRAINT fk_ss_pending_proposal FOREIGN KEY (pending_proposal_id)
    REFERENCES action_proposals(action_proposal_id) ON DELETE SET NULL ON UPDATE RESTRICT;

ALTER TABLE savitar_memory_entries
  ADD CONSTRAINT fk_mem_user FOREIGN KEY (user_id)
    REFERENCES user_accounts(user_id) ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE audit_logs
  ADD KEY ix_audit_tenant_actor_time (tenant_id, actor_type, created_at);

-- 9. Reconcile composite tenant-safe FKs on core business tables.
ALTER TABLE sales_leads
  DROP FOREIGN KEY fk_lead_prospect,
  DROP FOREIGN KEY fk_lead_location,
  DROP FOREIGN KEY fk_lead_assignee,
  DROP FOREIGN KEY fk_lead_listing,
  ADD CONSTRAINT fk_lead_prospect FOREIGN KEY (tenant_id, prospect_id)
    REFERENCES prospects(tenant_id, prospect_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_lead_location FOREIGN KEY (tenant_id, location_id)
    REFERENCES retail_locations(tenant_id, location_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_lead_assignee FOREIGN KEY (tenant_id, assigned_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_lead_listing FOREIGN KEY (tenant_id, primary_listing_id)
    REFERENCES vehicle_listings(tenant_id, listing_id) ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE action_proposals
  DROP FOREIGN KEY fk_proposal_lead,
  DROP FOREIGN KEY fk_proposal_assignee,
  DROP FOREIGN KEY fk_proposal_listing,
  DROP FOREIGN KEY fk_proposal_salesperson,
  DROP FOREIGN KEY fk_proposal_slot,
  ADD CONSTRAINT fk_proposal_lead FOREIGN KEY (tenant_id, lead_id)
    REFERENCES sales_leads(tenant_id, lead_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_proposal_assignee FOREIGN KEY (tenant_id, proposed_assignee_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_proposal_listing FOREIGN KEY (tenant_id, proposed_listing_id)
    REFERENCES vehicle_listings(tenant_id, listing_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_proposal_salesperson FOREIGN KEY (tenant_id, proposed_salesperson_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_proposal_slot FOREIGN KEY (tenant_id, proposed_test_drive_slot_id)
    REFERENCES test_drive_slots(tenant_id, test_drive_slot_id) ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE test_drive_bookings
  DROP FOREIGN KEY fk_booking_location,
  DROP FOREIGN KEY fk_booking_lead,
  DROP FOREIGN KEY fk_booking_listing,
  DROP FOREIGN KEY fk_booking_staff,
  DROP FOREIGN KEY fk_booking_slot,
  ADD CONSTRAINT fk_booking_location FOREIGN KEY (tenant_id, location_id)
    REFERENCES retail_locations(tenant_id, location_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_booking_lead FOREIGN KEY (tenant_id, lead_id)
    REFERENCES sales_leads(tenant_id, lead_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_booking_listing FOREIGN KEY (tenant_id, listing_id)
    REFERENCES vehicle_listings(tenant_id, listing_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_booking_staff FOREIGN KEY (tenant_id, assigned_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_booking_slot FOREIGN KEY (tenant_id, test_drive_slot_id)
    REFERENCES test_drive_slots(tenant_id, test_drive_slot_id) ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE follow_up_tasks
  DROP FOREIGN KEY fk_task_lead,
  DROP FOREIGN KEY fk_task_assignee,
  ADD CONSTRAINT fk_task_lead FOREIGN KEY (tenant_id, lead_id)
    REFERENCES sales_leads(tenant_id, lead_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT fk_task_assignee FOREIGN KEY (tenant_id, assigned_team_member_id)
    REFERENCES team_members(tenant_id, team_member_id) ON DELETE RESTRICT ON UPDATE RESTRICT;

-- 10. Drop superseded duplicate indexes left by earlier migrations.
ALTER TABLE permission_sets DROP INDEX uq_permission_set_tenant_code;
ALTER TABLE savitar_memory_entries DROP INDEX uq_mem_scope_key;

-- 11. Align support_messages FK and tenant-leading BI indexes with IdatenOps_schema_complete.sql.
ALTER TABLE support_messages
  ADD CONSTRAINT fk_sm_tenant FOREIGN KEY (tenant_id)
    REFERENCES tenants(tenant_id) ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE sales_leads
  DROP INDEX ix_lead_bi_created,
  ADD KEY ix_lead_bi_created (tenant_id, created_at, stage);

ALTER TABLE vehicle_listings
  DROP INDEX ix_listing_ageing,
  ADD KEY ix_listing_ageing (tenant_id, listing_status, acquired_at);

ALTER TABLE test_drive_bookings
  DROP INDEX ix_booking_bi_status,
  ADD KEY ix_booking_bi_status (tenant_id, booking_status, created_at);

ALTER TABLE policy_ingestion_jobs
  DROP INDEX ix_pij_status,
  ADD KEY ix_pij_tenant_status (tenant_id, job_status, created_at);
