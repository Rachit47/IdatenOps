-- Rollback for Migration 002 (MySQL 8.0.19+)
-- Status: PROPOSED / UNAPPLIED — Test against a disposable copy before using on real data.

ALTER TABLE test_drive_bookings DROP INDEX ix_booking_bi_status;
ALTER TABLE vehicle_listings DROP INDEX ix_listing_ageing;
ALTER TABLE sales_leads DROP INDEX ix_lead_bi_created;

DROP TABLE IF EXISTS policy_ingestion_jobs;
DROP TABLE IF EXISTS savitar_memory_entries;
DROP TABLE IF EXISTS savitar_sessions;
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS communication_messages;
DROP TABLE IF EXISTS communication_opt_outs;
DROP TABLE IF EXISTS communication_templates;
DROP TABLE IF EXISTS support_messages;
DROP TABLE IF EXISTS support_conversations;
DROP TABLE IF EXISTS customer_documents;
DROP TABLE IF EXISTS customer_saved_vehicles;
DROP TABLE IF EXISTS vehicle_media;
DROP TABLE IF EXISTS lead_notes;
