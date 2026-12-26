-- Shows run outcomes and error counts.
-- Expected: Seeded failures are deliberate test records, not real model errors.
USE IdatenOps;
SELECT run_status,COUNT(*) AS n,SUM(CASE WHEN error_code IS NOT NULL THEN 1 ELSE 0 END) AS errors FROM agent_runs GROUP BY run_status;
