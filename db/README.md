# Database Directory

- **`schema/IdatenOps_schema_complete.sql`** — Canonical **45-table** MySQL 8.0.19+ schema (`InnoDB`, `utf8mb4_0900_ai_ci`) for fresh installations.
- **`migrations/001..003_*.sql`** (+ `_rollback.sql`) — Additive, reversible upgrade scripts for migrating an existing database (run only after backup and testing on a disposable clone).
- **`reference/IdatenOps_schema_v1_baseline.sql`** — Archived original single-retailer schema (kept for historical reference only; do not use for new installs).
- **`queries/`** — Reference diagnostic SQL queries.
- **`seed/`** — Synthetic demo dataset and load scripts.
