-- Shows active task counts by assigned staff.
-- Expected: Use this as workload context, not as a substitute for staff availability.
USE IdatenOps;
SELECT tm.staff_code,tm.display_name,tm.job_title,COUNT(t.follow_up_task_id) AS active_tasks FROM team_members tm LEFT JOIN follow_up_tasks t ON t.assigned_team_member_id=tm.team_member_id AND t.task_status IN ('open','in_progress') WHERE tm.is_active=1 GROUP BY tm.team_member_id,tm.staff_code,tm.display_name,tm.job_title ORDER BY active_tasks DESC;
