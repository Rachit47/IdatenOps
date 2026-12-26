-- Inspect every audit event for one lead.
-- Expected: Replace 1 with a lead_id from sales_leads.
USE IdatenOps;
SELECT * FROM audit_logs WHERE target_type='sales_lead' AND target_id=1 ORDER BY created_at;
