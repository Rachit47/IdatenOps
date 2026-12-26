-- Finds leads with unknown contact permission.
-- Expected: Unknown permission must not be treated as permission granted.
USE IdatenOps;
SELECT p.prospect_code,p.display_name,l.lead_code,l.stage FROM prospects p JOIN sales_leads l ON l.prospect_id=p.prospect_id WHERE p.contact_permission='unknown';
