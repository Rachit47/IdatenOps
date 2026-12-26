# Synthetic Data Limitations

## Fictional data
Every dealership, staff member, customer, vehicle stock number, activity, proposal, booking and audit record in this package is invented. It is not real customer or dealership data. The policy documents are fictional internal operating rules, not actual policies or legal advice.

## Approved schema limits
The schema is intentionally unchanged. It does not contain tables or columns for:
- Full contact details, phone numbers or email addresses.
- A consent history ledger or purpose-specific consent. It stores only the current `contact_permission` value.
- Driving licence images, licence number, validity or class verification.
- Vehicle-specific insurance policies, cover, exclusions or excess.
- Full vehicle inspection checklists, defects, repairs or evidence files.
- Staff roster, leave, shift or training records.
- Complaint case management and resolution history.
- Price quotes, discount approvals, finance quotes or trade-in valuations.
- Lead assignment history.
- Workflow checkpoint persistence as a dedicated SQL table.

## How missing facts are handled
Where a scenario needs one of these facts, the scenario file or an internal activity note identifies the missing evidence. Agent Savitar should abstain or request human review. It must not infer a licence is valid, insurance is active, staff are on shift, or a complaint is resolved.

## Policy ingestion boundary
The approved ingestion service creates `policy_documents` and `policy_chunks`, then indexes Chroma. This package does not hand-write those rows because that could break the source hash, chunk IDs and vector IDs. The manifest carries owner, department, approval authority, scope and legal references that are not columns in the approved SQL table.

## Test data, not production readiness
The dataset is designed for local development and controlled evaluation. It is not a load test, a legal compliance certification, or proof that Agent Savitar is safe. Review the generated policy text and run the supplied tests before any production use.
