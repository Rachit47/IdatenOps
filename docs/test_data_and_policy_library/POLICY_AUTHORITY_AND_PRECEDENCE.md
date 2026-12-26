# Policy Authority and Precedence Guide

**Synthetic internal guide for Aarav Auto Exchange.** This guide is test material, not legal advice.

## Current-policy selection
1. Identify the date of the action being considered.
2. Exclude drafts, withdrawn documents, superseded versions and documents not yet effective.
3. Keep only approved documents whose effective date range covers that date.
4. Check the document scope. A narrow rule applies only to the named team, location or process.
5. Check approval authority and document owner. An unsigned draft is never a rule.
6. If two applicable current policies conflict and scope does not resolve the conflict, Agent Savitar must abstain and request Document Control review.
7. A historical policy may explain a past decision but cannot govern a current action.
8. A future-effective policy may be used only for a scenario dated on or after its effective date and only after it is approved.
9. Statute, rules and insurer contract are not replaced by internal policy. Refer legal ambiguity to the Privacy Lead or legal adviser and insurance ambiguity to the insurer/Operations Director.

## Version fixtures in this package
- DOC-003 v1.0: current approved lead recovery policy from 2026-03-01.
- DOC-003 v0.9: superseded historical version, effective 2025-08-01 through 2026-02-28. It contains an older contact-frequency rule.
- DOC-001 v1.0: current approved communication policy.
- DOC-001 v1.1: future-effective draft dated 2027-02-01. It must not override v1.0 on 2026-11-17.

## Ingestion and approval state
The existing ingestion service inserts each policy document with status `draft`, persists chunks in MySQL, and upserts vectors to Chroma. It does not approve policies. Review each source first. Then run the controlled status update in `db/seed/activate_reviewed_policy_versions.sql`. Do not mark a document approved merely because ingestion succeeded.
