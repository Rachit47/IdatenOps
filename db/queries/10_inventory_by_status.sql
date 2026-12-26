-- Shows listing and inspection combinations.
-- Expected: Only available listings with passed inspection should be considered for a test-drive candidate, subject to service checks.
USE IdatenOps;
SELECT listing_status,inspection_status,COUNT(*) AS records FROM vehicle_listings GROUP BY listing_status,inspection_status ORDER BY listing_status,inspection_status;
