# Synthetic MySQL seed data

## Important
- These are fictional records for local testing only.
- The SQL uses the approved schema as it exists in `db/schema/IdatenOps_schema.sql`. It does not add or alter tables.
- Run against a fresh local/demo database. The script uses explicit primary keys and is not safe to run twice without resetting the database.
- No real phone numbers, email addresses, street addresses, driving licence numbers or payment details are included.

## Run
1. Create a local MySQL 8.0.16+ database using the approved schema file.
2. Back up or drop only the disposable demo database if it already contains data.
3. Run `mysql -u <local_user> -p < db/seed/seed_all_synthetic.sql`.
4. Run the validation queries in `db/queries/`.
5. Ingest the policy Markdown files using the existing policy ingestion service.
6. Review the source documents and then run `activate_reviewed_policy_versions.sql`.

The seed includes 5 locations, 30 staff, 20 models, 72 listings, 150 prospects, 220 leads, 793 activities, 50 slots, 60 synthetic agent runs, 240 run events, 45 proposals, 160 tasks, 15 bookings and 80 audit records.

## Known limits
The approved schema does not support historical/purpose-specific consent, driving licence metadata, insurance policy records, full inspection checklists, staff rosters/leave, complaint cases, price quote approvals or lead assignment history. Those test conditions are represented only in evaluation narratives or notes where safe; they are not stored in invented columns.
