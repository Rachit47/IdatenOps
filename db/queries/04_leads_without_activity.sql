-- Finds leads with no recorded activity.
-- Expected: Should return a small or empty set; any result needs human review.
USE IdatenOps;
SELECT l.lead_id,l.lead_code,l.stage,l.created_at FROM sales_leads l LEFT JOIN lead_activities a ON a.lead_id=l.lead_id WHERE a.lead_activity_id IS NULL;
