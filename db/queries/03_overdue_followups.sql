-- Finds active leads with a due follow-up in the past.
-- Expected: Compare the latest customer activity before proposing contact.
USE IdatenOps;
SELECT l.lead_id,l.lead_code,p.display_name,l.stage,l.next_follow_up_at,p.contact_permission,MAX(a.occurred_at) AS latest_activity FROM sales_leads l JOIN prospects p ON p.prospect_id=l.prospect_id LEFT JOIN lead_activities a ON a.lead_id=l.lead_id WHERE l.stage NOT IN ('won','lost','invalid') AND l.next_follow_up_at < UTC_TIMESTAMP(3) GROUP BY l.lead_id,l.lead_code,p.display_name,l.stage,l.next_follow_up_at,p.contact_permission ORDER BY l.next_follow_up_at;
