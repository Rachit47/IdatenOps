-- Checks booked drives against listing and inspection status.
-- Expected: Historical bookings can remain after later listing changes; investigate using booking time and audit history.
USE IdatenOps;
SELECT b.booking_code,b.booking_status,b.created_at,v.stock_number,v.listing_status,v.inspection_status FROM test_drive_bookings b JOIN vehicle_listings v ON v.listing_id=b.listing_id WHERE v.inspection_status<>'passed' OR v.listing_status<>'available';
