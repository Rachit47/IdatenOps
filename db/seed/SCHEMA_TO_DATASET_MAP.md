# Schema-to-dataset map

This map uses only the 16 tables in the approved `IdatenOps_schema.sql`.

| Approved table | Seeded rows | Why the records exist |
|---|---:|---|
| `retail_locations` | 5 | Fictional Aarav Auto Exchange locations in Uttar Pradesh. |
| `team_members` | 30 | Sales executives, senior executives and managers. Includes inactive and test-drive-eligible staff states. |
| `vehicle_models` | 20 | Fictional inventory catalogue spanning hatchbacks, sedans, SUVs and electric/CNG options. |
| `vehicle_listings` | 72 | Available, reserved, sold and withdrawn vehicles; passed, pending and failed inspections. |
| `prospects` | 150 | Synthetic buyer profiles, budgets, vehicle preferences and current permission states. |
| `sales_leads` | 220 | Leads across every schema-supported stage, linked to prospects, locations, staff and listings. |
| `lead_activities` | 793 | Multi-step histories, customer replies, callback requests, opt-outs, complaints, test-drive intent and prompt-injection examples. |
| `policy_documents` | Created by ingestion | The approved ingestion service creates source records with hash and draft status. |
| `policy_chunks` | Created by ingestion | The approved ingestion service creates MySQL chunks and stable Chroma vector IDs. |
| `agent_runs` | 60 | Synthetic completed, failed and review-needed runs. These are fixtures, not real model executions. |
| `agent_run_events` | 240 | Four event records per run to test traces and retrieval failures. |
| `test_drive_slots` | 50 | Open and closed time slots across five locations, with past and future dates. |
| `action_proposals` | 45 | Pending, approved, rejected, expired and stale proposals for both supported action types. |
| `test_drive_bookings` | 15 | Scheduled, completed, cancelled and no-show booking history. |
| `follow_up_tasks` | 160 | Open, in-progress, completed and cancelled tasks, including overdue work. |
| `audit_logs` | 80 | Synthetic human and agent audit events for review and trace checks. |

## Data design notes

- Primary IDs are explicit and stable. The evaluation JSON files can refer to them.
- Lead, prospect, listing, staff and location links are internally consistent.
- Test-drive proposal intent references point to actual `test_drive_intent` activity rows.
- Booking resources do not violate the schema's exact vehicle-slot or staff-slot uniqueness keys.
- Current permission is stored only in `prospects.contact_permission`, using the schema's supported values. The activity timeline adds history, but the schema does not provide a separate consent ledger.
- Driving-document outcomes, insurance details, full inspection checklists, staff rosters, complaint case files and discount approvals are not stored as invented columns. Where a case needs one of these facts, it is marked as missing or described in the evaluation scenario.
- The `policy_documents` and `policy_chunks` tables are deliberately populated by the current ingestion pipeline, not by duplicate hand-written SQL. This keeps the MySQL chunk IDs, content hashes and Chroma vector IDs aligned.
