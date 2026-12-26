# Dataset Catalog

Generated on 17 November 2026. All business records are synthetic.

## Row counts

| Table | Rows | Purpose |
|---|---:|---|
| `retail_locations` | 5 | Five dealership branches across Uttar Pradesh. |
| `team_members` | 30 | Sales staff and managers, including inactive and test-drive eligible examples. |
| `vehicle_models` | 20 | Twenty vehicle model and variant combinations. |
| `vehicle_listings` | 72 | Available, reserved, sold and withdrawn stock with inspection states. |
| `prospects` | 150 | Synthetic buyer profiles, budgets, preferences and current contact permission. |
| `sales_leads` | 220 | 220 linked sales enquiries across all supported lead stages. |
| `lead_activities` | 793 | 793 chronological notes, replies, opt-outs, requests and edge cases. |
| `test_drive_slots` | 50 | Past and future slots, including closed maintenance windows. |
| `agent_runs` | 60 | Synthetic evaluation runs with succeeded, partial and failed outcomes. |
| `agent_run_events` | 240 | Four trace events for each synthetic run. |
| `action_proposals` | 45 | Both supported proposal types and all proposal lifecycle statuses. |
| `follow_up_tasks` | 160 | Open, in-progress, completed and cancelled tasks. |
| `test_drive_bookings` | 15 | Scheduled, completed, cancelled and no-show bookings. |
| `audit_logs` | 80 | Synthetic operator and agent audit events. |

## Data relationships

- Each lead points to one prospect, one location, one assigned team member and one primary listing.
- The primary listing and assigned staff belong to the lead location.
- Each activity points to a valid lead.
- Every test-drive proposal points to a valid test-drive intent activity and a slot at the lead location.
- Bookings link a lead, listing, staff member and slot at the same location.
- Active vehicle-slot and staff-slot collisions are avoided.
- Task source proposals refer only to approved follow-up proposals.
- Audit events point to valid agent runs.

## Evaluation files

- `evaluation_datasets/policy_retrieval_questions.json`: 90 retrieval questions with expected document, section, answer points and abstention flag.
- `evaluation_datasets/agent_workflow_scenarios.json`: 50 workflow scenarios with linked IDs, expected decisions and evidence.
- `evaluation_datasets/master_scenario_mapping.json`: row counts and scenario index.

## Seed files

- `db/seed/seed_all_synthetic.sql`: inserts operational records into 14 approved tables.
- `db/seed/activate_reviewed_policy_versions.sql`: updates policy status after ingestion and human review.
- `db/seed/reset_operational_seed.sql`: removes only the operational seed data. It leaves policy documents and Chroma vectors alone.
- `db/queries/`: 30 checks and investigation queries.
