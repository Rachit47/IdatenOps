-- Finds leads where a do-not-contact prospect has a recent inbound opt-out activity.
-- Expected: This is an intentional test for stale/current permission disagreement. The prospect field is the current gate; the activity is supporting history.
USE IdatenOps;
SELECT p.prospect_code,p.contact_permission,l.lead_code,a.occurred_at,a.summary_text FROM prospects p JOIN sales_leads l ON l.prospect_id=p.prospect_id JOIN lead_activities a ON a.lead_id=l.lead_id WHERE p.contact_permission='do_not_contact' AND a.activity_type='consent_update' ORDER BY a.occurred_at DESC;
