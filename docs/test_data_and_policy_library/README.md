# IdatenOps Test Data and Policy Library

This folder documents the synthetic dealership data, policy corpus and evaluation fixtures added to the IdatenOps project.

## Start here
1. Read `DATASET_CATALOG.md` and `SYNTHETIC_DATA_LIMITATIONS.md`.
2. Read `SQL_EXECUTION_GUIDE.md` before running the MySQL seed.
3. Read `POLICY_CATALOG.md` and `POLICY_AUTHORITY_AND_PRECEDENCE.md` before policy ingestion.
4. For the policy upload steps, read `INGESTION_RUNBOOK.md`.
5. Read `RAG_EVALUATION_GUIDE.md` and `AGENT_SCENARIO_GUIDE.md` before evaluating Savitar.

## Key folders
- `db/seed/`: full synthetic SQL, reset SQL, activation SQL and table map.
- `db/queries/`: 30 validation and debugging queries.
- `apps/api/data/knowledge_base/`: 15 current policies plus two version fixtures, manifest, source hashes and upload script.
- `evaluation_datasets/`: 90 retrieval questions, 50 workflow scenarios and master mapping.

All customer names, staff names, stock numbers and events are fictional. Legal references point to public official sources. The policy documents are fictional internal rules, not legal advice or actual dealership policies.
