-- Checks won/lost/invalid stages and closure timestamps.
-- Expected: This check should return no rows.
USE IdatenOps;
SELECT lead_id,lead_code,stage,closed_at FROM sales_leads WHERE (stage IN ('won','lost','invalid') AND closed_at IS NULL) OR (stage NOT IN ('won','lost','invalid') AND closed_at IS NOT NULL);
