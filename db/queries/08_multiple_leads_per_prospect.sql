-- Finds prospects with more than one lead.
-- Expected: Review as possible repeat enquiries, not automatic duplicates.
USE IdatenOps;
SELECT p.prospect_code,p.display_name,COUNT(*) AS lead_count,GROUP_CONCAT(l.lead_code ORDER BY l.created_at) AS leads FROM prospects p JOIN sales_leads l ON l.prospect_id=p.prospect_id GROUP BY p.prospect_id,p.prospect_code,p.display_name HAVING COUNT(*)>1;
