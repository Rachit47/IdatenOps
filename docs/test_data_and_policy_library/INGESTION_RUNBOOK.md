# Policy ingestion runbook

This runbook follows the existing IdatenOps policy ingestion route. It does not add a new API or change application code.

## What the current code does
1. `POST /api/policies` accepts one Markdown, PDF or TXT file.
2. The local-only route stores the source file under the configured policy source root.
3. `DocumentParser` reads Markdown as UTF-8.
4. `RecursiveChunker` defaults to 512 whitespace-separated words with 75 words of overlap. It preserves Markdown heading names as chunk section titles.
5. `MySQLPolicyIngestionRepository` writes `policy_documents` and `policy_chunks` in one MySQL transaction. It stores the content SHA-256 and stable vector IDs.
6. The indexer creates embeddings and upserts to the configured Chroma collection. The defaults are `.data/chroma` and `policy_chunks`.
7. New policy rows start with `status='draft'`. The indexer does not approve them. Retrieval checks approval status in MySQL.

Chroma metadata currently includes `policy_chunk_id`, `policy_document_id`, `document_code`, `version_label`, optional `section_title`, and page fields. The extra manifest fields such as owner, department, scope and legal references are not copied into Chroma by the current implementation. They remain in `manifest.json`. Do not assume the vector store filters by those fields.

## Before ingestion
- Create and select your local MySQL database from the approved schema.
- Set the environment values from `.env.example`, especially `IDATENOPS_DATABASE_URL`, `IDATENOPS_EMBEDDING_MODEL`, `IDATENOPS_CHROMA_PERSIST_DIR`, `IDATENOPS_CHROMA_COLLECTION` and `IDATENOPS_POLICY_SOURCE_ROOT`.
- Install the project's Python dependencies. The embedding model must be available locally or downloadable in your environment.
- Start the FastAPI app on `127.0.0.1:8000`. The policy route allows loopback requests only. Do not expose it to a network.

## Upload all policy files on Windows
From the `idatenops` project root, run PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\apps\api\data\knowledge_base\ingest_all_policies.ps1
```

The script uploads 17 source versions from the manifest. It stops on the first failed request. If it stops, inspect the API log and MySQL/Chroma state before retrying. The ingestion service is idempotent for the same code, version and content hash. A different file under an existing code/version returns a conflict.

## Verify before activation
Run `db/queries/23_policy_version_status.sql` and `db/queries/24_policy_chunks_by_document.sql`. Confirm each source has the expected document row, chunks and vector count. Confirm the SHA-256 values against `source_hashes.json` where applicable. Do not run the activation SQL if any document failed indexing.

## Approve reviewed versions
After a human reviews the documents and successful ingestion, run:

```powershell
mysql -u <local_user> -p < db/seed/activate_reviewed_policy_versions.sql
```

This marks DOC-001 through DOC-015 v1.0 as approved, marks DOC-003 v0.9 superseded, and keeps DOC-001 v1.1 as a draft with a future effective date. Run the policy status query again.

## Important safety note
The batch script uploads the historical and future test fixtures too. They are intentionally retained for version-conflict tests. Their status and effective dates prevent them from becoming current evidence. The agent must still check the MySQL policy status and effective date for every retrieved chunk.
