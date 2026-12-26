-- Shows the lead mix by actual stage values.
-- Expected: Expect all supported stages to appear.
USE IdatenOps;
SELECT stage, COUNT(*) AS lead_count FROM sales_leads GROUP BY stage ORDER BY lead_count DESC;
