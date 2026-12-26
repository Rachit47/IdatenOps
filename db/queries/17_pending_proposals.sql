-- Shows proposals waiting for human review.
-- Expected: No pending proposal should execute without a separate approval action.
USE IdatenOps;
SELECT ap.action_proposal_id,ap.title,ap.action_type,ap.priority,l.lead_code,ap.expires_at FROM action_proposals ap JOIN sales_leads l ON l.lead_id=ap.lead_id WHERE ap.proposal_status='pending' ORDER BY ap.priority,ap.created_at;
