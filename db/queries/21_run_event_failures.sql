-- Shows failed workflow steps.
-- Expected: At least a few synthetic policy retrieval failures are included.
USE IdatenOps;
SELECT r.agent_run_id,r.run_uuid,e.event_sequence,e.component_name,e.event_type,e.error_code,e.error_summary FROM agent_run_events e JOIN agent_runs r ON r.agent_run_id=e.agent_run_id WHERE e.event_status='failed';
