# SQL Execution Guide

## Before running
- Use MySQL 8.0.16 or later so enforced CHECK constraints are supported.
- Use a dedicated local database named `IdatenOps`.
- Apply the approved schema first: `db/schema/IdatenOps_schema.sql`.
- Back up or recreate the disposable demo database before loading seed data.
- Never run this seed against production or real customer data.

## Load the seed
From the `idatenops` project root:

```powershell
mysql -u <local_user> -p < db/seed/seed_all_synthetic.sql
```

The file inserts 14 operational tables in dependency order. It uses fixed primary keys and is not safe to run twice without resetting the operational seed.

## Verify the load
Run `db/queries/01_table_row_counts.sql`, then the remaining queries in `db/queries/`. The catalog lists expected row counts. Check all orphan, unique booking, status and timestamp queries.

## Safe reset
Only use `db/seed/reset_operational_seed.sql` against the disposable local demo database. It deletes the operational seed tables in reverse dependency order. It does not delete `policy_documents`, `policy_chunks`, retained source files or Chroma vectors. Follow the separate policy reset steps in the ingestion runbook if you need a full knowledge-base reset.

## Policy lifecycle
Policy documents and chunks are created by the existing ingestion API, not by `seed_all_synthetic.sql`. Read `INGESTION_RUNBOOK.md`. Run `activate_reviewed_policy_versions.sql` only after a human has reviewed all sources and MySQL/Chroma indexing has succeeded.

## Validation note
The seed was checked against the approved schema column names, row shapes, foreign-key links, booking location links, unique active booking resources, status values and timestamp order. A live MySQL execution was not available during package preparation. You must run it locally before relying on the data.
