-- Finds closed leads that still have active tasks.
-- Expected: Review whether the task should be cancelled or retained for a documented reason.
USE IdatenOps;
SELECT l.lead_code,l.stage,t.task_code,t.task_status FROM sales_leads l JOIN follow_up_tasks t ON t.lead_id=l.lead_id WHERE l.stage IN ('won','lost','invalid') AND t.task_status IN ('open','in_progress');
