-- Summarizes booking outcomes.
-- Expected: Expect scheduled, completed, cancelled and no_show examples.
USE IdatenOps;
SELECT booking_status,COUNT(*) AS booking_count FROM test_drive_bookings GROUP BY booking_status;
