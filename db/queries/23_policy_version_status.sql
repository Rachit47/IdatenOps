-- Lists policy versions and status after ingestion and approval.
-- Expected: Review draft, approved, superseded and future-effective records.
USE IdatenOps;
SELECT document_code,title,version_label,status,effective_from,effective_to,source_path FROM policy_documents ORDER BY document_code,version_label;
