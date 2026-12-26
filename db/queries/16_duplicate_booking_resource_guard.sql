-- Checks active vehicle-slot and staff-slot collisions.
-- Expected: Both result sets should be empty because schema unique keys prevent exact duplicates.
USE IdatenOps;
SELECT listing_id,test_drive_slot_id,COUNT(*) AS n FROM test_drive_bookings WHERE booking_status IN ('scheduled','checked_out') GROUP BY listing_id,test_drive_slot_id HAVING COUNT(*)>1;
-- Staff-slot conflicts
SELECT assigned_team_member_id,test_drive_slot_id,COUNT(*) AS n FROM test_drive_bookings WHERE booking_status IN ('scheduled','checked_out') GROUP BY assigned_team_member_id,test_drive_slot_id HAVING COUNT(*)>1;
