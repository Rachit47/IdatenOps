# Database Migration Proposal (Unapplied — Pending User Approval)

> **Important:** None of these migrations have been executed against your real MySQL database, and `db/schema/IdatenOps_schema.sql` has NOT been modified.

## Files Prepared
1. [001_multi_tenant_identity_and_permissions.sql](file:///C:/Users/DELL/Desktop/IdatenOps/db/migrations/001_multi_tenant_identity_and_permissions.sql) + rollback
2. [002_customer_portal_comms_and_memory.sql](file:///C:/Users/DELL/Desktop/IdatenOps/db/migrations/002_customer_portal_comms_and_memory.sql) + rollback
3. [003_vector_audience_provenance_and_constraints.sql](file:///C:/Users/DELL/Desktop/IdatenOps/db/migrations/003_vector_audience_provenance_and_constraints.sql) + rollback
4. [IdatenOps_schema_complete.sql](file:///C:/Users/DELL/Desktop/IdatenOps/db/schema/IdatenOps_schema_complete.sql) — canonical 43-table fresh-install schema (original `IdatenOps_schema.sql` preserved untouched)

## 1. Reason for Changes
- Enable **multi-tenant SaaS isolation** (`tenants`, `tenant_settings`, `tenant_id` on core business tables).
- Implement the **minimal 5-identity model** (`platform_admin`, `dealership_owner`, `dealership_admin`, `customer`, `ai_agent`/`system`) with **flexible permission sets, teams, and location assignments** — zero mandatory Sales Exec/Manager/Inventory Manager roles.
- Separate **AI agent identities** (`ai_agent_identities`) and **actor attribution** on `audit_logs` (`actor_id`, `requesting_user_id`, `acting_agent_id`, `capability_name`, `validation_result`, `approval_ref`).
- Add **3-level workflow autonomy & kill-switch controls** (`workflow_controls`).
- Support **Customer Portal**, **Controlled Communication Engine** (official WhatsApp Business Platform, Email, SMS, In-app), **Savitar 2-level Memory**, **failed policy ingestion tracking**, and **BI/ageing indexes**.
- Support **Vector DB v2 metadata & Customer-AI safety** (`policy_documents.audience`, `policy_chunks.{page_start,page_end,embedding_model,embedding_dimensions}`, `vector_index_registry`), explicit `vehicle_listings.is_published`/`public_summary`, `test_drive_bookings.rescheduled_from_booking_id`, `audit_logs` actor check constraint, and MySQL 8 `NULL`-safe uniqueness (`savitar_memory_entries`, `permission_sets`).
- For fresh databases, `IdatenOps_schema_complete.sql` also upgrades global unique keys (`location_code`, `staff_code`, `stock_number`, `prospect_code`, `lead_code`, `(document_code, version_label)`, `slot_code`, `booking_code`, `task_code`, `idempotency_key`) to composite `(tenant_id, ...)` uniqueness and sets `tenant_id NOT NULL` on all operational tables (`vehicle_models` remains a shared global catalog).

## 2. Effect on Existing Data
- **Zero destructive changes:** No `DROP TABLE`, `TRUNCATE`, or column removals in forward migrations.
- `tenant_id` is added **nullable** on existing tables so existing single-retailer rows remain valid.
- After running on a disposable clone, create a default tenant row, backfill `tenant_id`, verify zero `NULL` rows, and then tighten `NOT NULL` + foreign keys in a follow-up migration `003`.

## 3. Rollback Plan
1. Run `003_vector_audience_provenance_and_constraints_rollback.sql` first.
2. Run `002_customer_portal_comms_and_memory_rollback.sql` second.
3. Run `001_multi_tenant_identity_and_permissions_rollback.sql` third.
4. This cleanly restores the exact Phase 9 16-table schema shape.

## 4. Effect on Existing Application Code
- All existing Phase 9 repositories (`leads/lead_repository.py`, `actions/approval_service.py`, `test_drives/booking_service.py`, `audit/trace_recorder.py`, `knowledge/*`) continue to work unchanged because new columns are nullable and new tables are additive.
- New `/api/v1/*` services strictly filter by `tenant_id` and write extended audit attribution.

## 5. Approval & Test Steps (When Ready)
1. Take a full `mysqldump` backup.
2. Create a disposable database clone (`IdatenOps_migration_test`).
3. Apply `001` then `002` then `003`, run row-count & constraint checks, then test rollbacks `003` -> `002` -> `001`.
4. Confirm results before approving execution on your real database.
