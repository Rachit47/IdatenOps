-- Shows inbound replies from the last seven days.
-- Expected: A recent reply may make an older follow-up proposal stale.
USE IdatenOps;
SELECT l.lead_code,p.display_name,a.activity_type,a.channel,a.outcome,a.occurred_at,a.summary_text FROM lead_activities a JOIN sales_leads l ON l.lead_id=a.lead_id JOIN prospects p ON p.prospect_id=l.prospect_id WHERE a.direction='inbound' AND a.occurred_at >= UTC_TIMESTAMP(3)-INTERVAL 7 DAY ORDER BY a.occurred_at DESC;
