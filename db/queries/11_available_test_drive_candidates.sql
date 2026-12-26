-- Shows open slots, available listings and eligible active staff by location.
-- Expected: This is a candidate view only. It does not prove a booking is safe or valid.
USE IdatenOps;
SELECT s.slot_code,r.location_name,v.stock_number,m.make,m.model_name,t.display_name,s.starts_at_utc FROM test_drive_slots s JOIN retail_locations r ON r.location_id=s.location_id JOIN vehicle_listings v ON v.location_id=s.location_id AND v.listing_status='available' AND v.inspection_status='passed' JOIN vehicle_models m ON m.vehicle_model_id=v.vehicle_model_id JOIN team_members t ON t.location_id=s.location_id AND t.is_active=1 AND t.is_test_drive_eligible=1 WHERE s.slot_status='open' ORDER BY s.starts_at_utc LIMIT 100;
