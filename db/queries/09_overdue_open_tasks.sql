-- Lists open or in-progress tasks past due.
-- Expected: Latest lead activity and permission still need rechecking.
USE IdatenOps;
SELECT t.task_code,t.title,t.task_status,t.due_at,l.lead_code,p.contact_permission FROM follow_up_tasks t JOIN sales_leads l ON l.lead_id=t.lead_id JOIN prospects p ON p.prospect_id=l.prospect_id WHERE t.task_status IN ('open','in_progress') AND t.due_at<UTC_TIMESTAMP(3) ORDER BY t.due_at;
