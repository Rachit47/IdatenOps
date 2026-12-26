# Aarav Auto Exchange policy corpus

All Markdown files in this folder are fictional internal policies created for IdatenOps testing. They are not real company policies or legal advice. The documents include 15 current policy topics plus two deliberate version fixtures.

## Ingest
Use the existing `build_policy_knowledge_runtime()` and `ingest_policy_source()` path. The runtime reads the configured source root, uses the existing parser and `RecursiveChunker`, persists policy documents/chunks in MySQL, and indexes vectors in the configured Chroma collection.

The code defaults to 512 whitespace-separated words per chunk and 75 words overlap, unless environment settings override them. Markdown headings are kept as section titles. Each section is chunked separately.

Ingestion creates `policy_documents.status='draft'`. Do not assume an ingested policy is approved. Review the file, confirm its hash and metadata, then use the controlled activation SQL. The policy manifest contains extra metadata not represented by the approved SQL schema.

For Windows batch upload, use `ingest_all_policies.ps1`. Read `docs/test_data_and_policy_library/INGESTION_RUNBOOK.md` before running it.
