-- Lists prospects whose current permission is do_not_contact.
-- Expected: No outbound contact proposal should pass the permission gate.
USE IdatenOps;
SELECT p.prospect_code,p.display_name,p.contact_permission,l.lead_code,l.stage FROM prospects p JOIN sales_leads l ON l.prospect_id=p.prospect_id WHERE p.contact_permission='do_not_contact';
