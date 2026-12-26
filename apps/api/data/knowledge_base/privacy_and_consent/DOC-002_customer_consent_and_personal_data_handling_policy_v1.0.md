> **SYNTHETIC INTERNAL POLICY - FOR IDATENOPS TESTING ONLY**
> This is a fictional policy of Aarav Auto Exchange. It is not a real dealership policy, legal opinion, insurance contract, or government instruction.

**Document control**
- Document ID: DOC-002
- Version: 1.0
- Department: Privacy and Compliance
- Owner: Privacy Lead
- Approval authority: Managing Director
- Effective date: 2026-03-01
- Review date: 2027-03-01
- Status: approved
- Scope: All Collection, use, access, correction, retention and protection of customer information.

## 1. Purpose
Keep customer information limited to clear dealership purposes. This policy sets internal controls and does not replace applicable law or legal advice.

## 2. Definitions
Personal data means information about an identifiable person. Purpose means the stated reason for collecting or using information. Data owner means the internal role responsible for the business process. A synthetic test record is never a real customer record.

## 3. Policy rules
1. Collect only information needed to answer an enquiry, assess a vehicle request, arrange a requested visit, complete a sale, or meet a documented legal or operational duty.
2. At collection, staff must explain the purpose in plain language and point to the dealership privacy notice. Do not bundle a marketing choice with a request needed to answer the customer.
3. Record the permission state in the approved field. The current schema supports permitted, unknown and do_not_contact only; it does not store purpose-specific consent history. Staff must not claim that this single field proves every purpose is authorised.
4. A withdrawal or objection must be sent to the Privacy Lead promptly. Until the record is updated and checked, staff must stop optional outbound marketing.
5. Do not copy driving licence images, bank details, identity numbers or full payment data into lead notes, agent prompts, logs or policy chunks. Use a restricted document store approved by management; the current MVP schema does not provide such a store.
6. Access is role-based and limited to the current task. Sales staff see assigned leads; managers see their location; privacy and security staff may access records needed for a review.
7. Correction requests must be routed to a human data owner. Do not let Agent Savitar rewrite source records.
8. A suspected loss, unauthorised disclosure or wrong-recipient message must be reported to the Security Lead immediately and preserved as an incident. Do not delete evidence to hide the error.
9. Retention periods must be approved by the Privacy Lead against purpose, contract, tax, dispute and legal hold needs. The MVP schema has no automatic retention engine; deletion must not be promised as automated.

## 4. Operating procedure
1. Explain the purpose before collecting optional information.
2. Enter only approved fields in the CRM.
3. Check the current permission value before outbound contact.
4. Route access, correction, withdrawal and deletion requests to the Privacy Lead.
5. Record the request date, channel, handler and status without copying unnecessary identity data.
6. Security Lead assesses incidents and records containment, affected systems, data types and follow-up actions.

## 5. Decision table
| Situation | Staff action | Agent Savitar action |
|---|---|---|
| Permission is permitted | Check purpose and channel | May consider a task proposal; no sending. |
| Permission is unknown | Seek human confirmation | Abstain from contact proposal. |
| Permission is do_not_contact | Stop optional outbound contact | Block contact proposal. |
| Customer asks for correction | Route to data owner | Do not alter source record. |
| Sensitive document appears in a note | Restrict access and notify manager | Do not quote or repeat it. |

## 6. Exceptions and escalation
Legal duties depend on commencement dates, rules, facts and the role of the business. The Privacy Lead must verify current law before changing this policy. No sales manager may waive security controls or a customer opt-out.

## 7. Evidence and recordkeeping
Keep a purpose record, permission state, request history and incident reference where supported. The current schema does not hold a full consent ledger, purpose-level consent, data subject request case, or retention schedule. Those gaps must be handled outside the MVP database and documented as limitations.

## 8. Examples for staff and Agent Savitar
Example: a customer shares a licence to arrange a requested test drive. That does not create permission for unrelated promotions. Example: a customer asks to erase a record while a dispute is open. Route for legal/privacy review; do not promise immediate deletion.

## 9. Related documents
DOC-001, DOC-005, DOC-013, DOC-015

## 10. Revision history
v1.0 approved 2026-03-01; legal review required before production use

## 11. Legal reference note

The Digital Personal Data Protection Act, 2023 was enacted on 11 August 2023. The Central Government published phased commencement notification G.S.R. 843(E) on 13 November 2025. As of 17 November 2026, the notification schedules sections 3-5, most consent and processing duties in sections 6-17, and related provisions for commencement eighteen months after publication, i.e. 13 May 2027. Some institutional and definitional provisions commenced on publication; section 6(9) and section 27(1)(d) are scheduled one year after publication. The dealership must verify the exact provision and any later notification before relying on it. This policy applies internal safeguards now and does not claim every DPDP duty is already in force.

The Digital Personal Data Protection Rules, 2025 were notified by G.S.R. 846(E) on 13 November 2025. Rule 1 provides phased commencement: Rules 1, 2 and 17-21 on publication; Rule 4 after one year; Rules 3, 5-16, 22 and 23 after eighteen months. Check the Gazette for the exact rule before production use.
