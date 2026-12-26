-- Shows chunk counts by policy document.
-- Expected: After ingestion, each Markdown policy should have one or more chunks.
USE IdatenOps;
SELECT d.document_code,d.version_label,d.status,COUNT(c.policy_chunk_id) AS chunk_count FROM policy_documents d LEFT JOIN policy_chunks c ON c.policy_document_id=d.policy_document_id GROUP BY d.policy_document_id,d.document_code,d.version_label,d.status ORDER BY d.document_code,d.version_label;
