-- Counts proposals by status and action.
-- Expected: Expect pending, approved, rejected, expired and stale statuses.
USE IdatenOps;
SELECT action_type,proposal_status,COUNT(*) AS n FROM action_proposals GROUP BY action_type,proposal_status ORDER BY action_type,proposal_status;
