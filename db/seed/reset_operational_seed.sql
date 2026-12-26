-- WARNING: Deletes all synthetic operational seed records from the selected database.
-- Use ONLY on the disposable local IdatenOps demo database.
-- This does NOT delete policy_documents, policy_chunks, retained policy source files or Chroma vectors.
USE IdatenOps;
SELECT DATABASE() AS database_being_reset;
START TRANSACTION;
DELETE FROM audit_logs;
DELETE FROM test_drive_bookings;
DELETE FROM follow_up_tasks;
DELETE FROM action_proposals;
DELETE FROM agent_run_events;
DELETE FROM agent_runs;
DELETE FROM lead_activities;
DELETE FROM sales_leads;
DELETE FROM prospects;
DELETE FROM vehicle_listings;
DELETE FROM vehicle_models;
DELETE FROM test_drive_slots;
DELETE FROM team_members;
DELETE FROM retail_locations;
COMMIT;
ALTER TABLE retail_locations AUTO_INCREMENT=1;
ALTER TABLE team_members AUTO_INCREMENT=1;
ALTER TABLE vehicle_models AUTO_INCREMENT=1;
ALTER TABLE vehicle_listings AUTO_INCREMENT=1;
ALTER TABLE prospects AUTO_INCREMENT=1;
ALTER TABLE sales_leads AUTO_INCREMENT=1;
ALTER TABLE lead_activities AUTO_INCREMENT=1;
ALTER TABLE test_drive_slots AUTO_INCREMENT=1;
ALTER TABLE agent_runs AUTO_INCREMENT=1;
ALTER TABLE agent_run_events AUTO_INCREMENT=1;
ALTER TABLE action_proposals AUTO_INCREMENT=1;
ALTER TABLE follow_up_tasks AUTO_INCREMENT=1;
ALTER TABLE test_drive_bookings AUTO_INCREMENT=1;
ALTER TABLE audit_logs AUTO_INCREMENT=1;
