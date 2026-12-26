-- Checks core relationships for orphan records.
-- Expected: Every SELECT should return zero rows.
USE IdatenOps;
SELECT l.lead_id FROM sales_leads l LEFT JOIN prospects p ON p.prospect_id=l.prospect_id WHERE p.prospect_id IS NULL;
SELECT a.lead_activity_id FROM lead_activities a LEFT JOIN sales_leads l ON l.lead_id=a.lead_id WHERE l.lead_id IS NULL;
SELECT t.follow_up_task_id FROM follow_up_tasks t LEFT JOIN sales_leads l ON l.lead_id=t.lead_id WHERE l.lead_id IS NULL;
SELECT b.test_drive_booking_id FROM test_drive_bookings b LEFT JOIN test_drive_slots s ON s.test_drive_slot_id=b.test_drive_slot_id WHERE s.test_drive_slot_id IS NULL;
