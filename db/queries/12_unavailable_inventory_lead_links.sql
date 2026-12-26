-- Finds leads whose primary listing is not available or has not passed inspection.
-- Expected: Agent Savitar should not propose a booking using the stale listing reference.
USE IdatenOps;
SELECT l.lead_code,v.stock_number,v.listing_status,v.inspection_status FROM sales_leads l JOIN vehicle_listings v ON v.listing_id=l.primary_listing_id WHERE v.listing_status<>'available' OR v.inspection_status<>'passed';
