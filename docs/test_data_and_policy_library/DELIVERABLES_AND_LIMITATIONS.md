# IdatenOps synthetic records and policy library

Generated: 17 November 2026
Fictional dealership: Aarav Auto Exchange

## Included data volumes
{
  "retail_locations": 5,
  "team_members": 30,
  "vehicle_models": 20,
  "vehicle_listings": 72,
  "prospects": 150,
  "sales_leads": 220,
  "lead_activities": 793,
  "test_drive_slots": 50,
  "agent_runs": 60,
  "agent_run_events": 240,
  "action_proposals": 45,
  "follow_up_tasks": 160,
  "test_drive_bookings": 15,
  "audit_logs": 80
}

## Included policy files
- 15 substantive policy documents, DOC-001 through DOC-015, version 1.0.
- DOC-003 v0.9 as a superseded historical version fixture.
- DOC-001 v1.1 as a future-effective draft fixture.
- Policy manifest, authority/precedence guide and legal reference register.

## Evaluation
- 90 RAG retrieval questions.
- 50 Agent Savitar workflow scenarios.
- Master mapping file connects workflow scenarios to seeded prospect, lead, listing, staff and policy identifiers.

## Schema alignment
The only database tables used are those in the approved schema: retail_locations, team_members, vehicle_models, vehicle_listings, prospects, sales_leads, lead_activities, policy_documents, policy_chunks, agent_runs, agent_run_events, test_drive_slots, action_proposals, test_drive_bookings, follow_up_tasks and audit_logs.

The seed SQL populates all operational tables except policy_documents and policy_chunks. Those two tables are populated by the existing ingestion pipeline so MySQL and Chroma remain aligned. The activation SQL is separate and must only be run after human review and successful indexing.

## Intentional boundaries
The schema cannot faithfully store every requested scenario. It has one current permission field, not a consent history ledger. It lacks document verification records, insurer details, full inspection forms, staff roster/leave, complaint cases, discount approvals and customer contact details. Do not add these fields or tables without a schema change request. Some scenarios test the agent's abstention when information is missing.

## Validation status
SQL syntax was generated from the approved schema column lists and reviewed for dependency order. A live MySQL execution was not performed in this environment. Run the supplied validation queries on your local MySQL instance before using the data for end-to-end tests.
