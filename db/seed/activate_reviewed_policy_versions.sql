-- Run ONLY after each policy has been reviewed and successfully ingested into MySQL and Chroma.
-- Ingestion creates records with status='draft'. This script promotes the reviewed current versions.
-- Historical and future fixtures stay non-current. Confirm source files and hashes before running.
USE IdatenOps;
START TRANSACTION;
UPDATE policy_documents SET status='superseded', effective_from='2025-08-01', effective_to='2026-02-28' WHERE document_code='DOC-003' AND version_label='0.9';
UPDATE policy_documents SET status='approved', effective_from='2026-03-01', effective_to=NULL WHERE document_code='DOC-003' AND version_label='1.0';
UPDATE policy_documents SET status='approved', effective_from='2026-03-01', effective_to=NULL WHERE document_code<>'DOC-003' AND version_label='1.0';
-- DOC-001 v1.1 is a future-effective draft. It must not be activated before its review and effective date.
UPDATE policy_documents SET status='draft', effective_from='2027-02-01', effective_to=NULL WHERE document_code='DOC-001' AND version_label='1.1';
COMMIT;
