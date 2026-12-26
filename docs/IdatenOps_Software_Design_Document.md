# Idaten Ops

## AI-assisted operating platform for pre-owned automotive retail.

**Tagline:** Recover missed leads. Make every next step count.

Idaten Ops is a multi-tenant backend platform for pre-owned car dealerships. It brings dealership operations, a customer-facing portal, an owner command centre, and its controlled AI assistant — **Agent Savitar** — onto one shared source of truth.

Agent Savitar helps dealerships handle overdue enquiries, investigate buyer history, check inventory and appointment slots, retrieve approved procedures, and prepare structured actions. Depending on the dealership's configured autonomy rules, low-risk routine steps can run automatically within fixed backend boundaries, while sensitive actions wait for human approval:

- **Internal follow-up tasks** assigned to dealership staff to review a lead or contact a buyer.
- **Test-drive bookings** when the buyer has clearly requested a drive, contact is permitted, and a valid vehicle, salesperson, and time slot are available.
- **Customer assistance** using only published vehicles and approved customer-facing dealership information.
- **Controlled communications** through approved official channels (`whatsapp_business`, `email`, `sms`, `in_app`) when the workflow is enabled and the customer has consented.

A follow-up task is an internal work item assigned to a team member; it does not place a call or send a message by itself. Sensitive agent proposals require human approval before changing business records. The backend rechecks the latest database state, runs the approved change inside a transaction, and records what happened.

Demo leads, buyers, staff, listings, and bookings are generated sample data. Vehicle specifications may cite manufacturer sources; sample listing prices and stock status are not live market data.

## 1. Functional Requirements

### 1.1 Lead Recovery Requirements

| ID      | Requirement |
|:--------|:------------|
| `FR-01` | The system shall identify open leads whose follow-up deadlines have passed using deterministic business rules. |
| `FR-02` | Agent Savitar shall investigate eligible leads using lead history, contact permissions, existing tasks, inventory records, and relevant sales procedures. |
| `FR-03` | The agent shall propose an internal follow-up task or a test-drive booking supported by recorded evidence. |
| `FR-04` | Each proposal shall include its supporting facts and applicable procedure references. |
| `FR-05` | An authorized dealership user shall be able to approve or reject every agent-proposed action that requires human review. |
| `FR-06` | The backend shall revalidate the relevant business records before executing an approved action. |
| `FR-07` | The system shall reject stale or conflicting proposals and display the reason. |
| `FR-08` | The system shall record action outcomes and associate them with the relevant agent trace. |
| `FR-09` | Staff shall be able to record real-world outcomes that the system cannot independently verify. |

### 1.2 Test-Drive Booking Requirements

| ID      | Requirement |
|:--------|:------------|
| `FR-10` | The system shall allow authorized staff to create a test-drive booking manually using the same business validation rules as agent-proposed bookings. |
| `FR-11` | The system shall permit a test-drive proposal only when recorded inbound activity clearly establishes the buyer's request. |
| `FR-12` | The system shall require contact permission to be `permitted` before proposing a test-drive booking. |
| `FR-13` | The system shall validate the vehicle's location, availability, and inspection status, as well as the salesperson's eligibility and location, before booking. |
| `FR-14` | The system shall validate slot availability when displaying slots and recheck it when an approved booking is executed. |
| `FR-15` | The system shall prevent duplicate bookings and conflicting reservations, including concurrent booking attempts. |
| `FR-16` | The system shall reserve a slot only after successful approval and validation. |
| `FR-17` | The system shall support the booking states `scheduled`, `checked_out`, `returned`, `completed`, `cancelled`, and `no_show`, subject to the documented lifecycle rules. |
| `FR-18` | The system shall keep a checked-out vehicle unavailable until staff records its actual return and no other hold applies. |
| `FR-19` | The system shall display an overdue-return alert when a checked-out vehicle passes its expected return time. |
| `FR-20` | The system shall display an unresolved appointment outcome when a slot ends without a recorded outcome, without automatically inferring a no-show. |
| `FR-21` | The system shall retain customer-confirmation status as `not_recorded` until staff records a confirmation outcome. |

### 1.3 Agent Trace, Activity, and Audit Requirements

| ID      | Requirement |
|:--------|:------------|
| `FR-22` | The system shall record observable agent execution events, including tool calls, retrieval results, decisions, failures, and action outcomes. |
| `FR-23` | The system shall associate proposals and their execution outcomes with the relevant agent run and trace. |
| `FR-24` | The system shall record approvals, rejections, and important business changes with their actor identity (`human`, `ai_agent`, or `system`), outcome, and timestamp. |
| `FR-25` | The system shall distinguish proposed actions from actions that were actually executed. |

### 1.4 Knowledge and Failure Handling Requirements

| ID | Requirement |
|---|---|
| `FR-26` | The agent shall retrieve relevant sales-procedure evidence and provide source references with recommendations when suitable evidence is available. |
| `FR-27` | The system shall report when suitable procedure evidence cannot be found rather than inventing a policy or citation. |
| `FR-28` | The system shall record relevant model, MCP, database, and retrieval failures in the agent trace when the trace service remains available. |
| `FR-29` | The system shall prevent failed validation or execution from being reported as a successful business action. |
| `FR-30` | The system shall keep database-backed workspace functions usable when agent-specific dependencies fail, provided the database and required backend components remain available. |

### 1.5 Accounts, Permissions, and Multi-Tenancy

| ID      | Requirement |
|:--------|:------------|
| `FR-31` | The platform shall support five primary identity types: `platform_admin`, `dealership_owner`, `dealership_admin`, `customer`, and `ai_agent` / `system`. |
| `FR-32` | Dealership employees shall receive flexible permission sets, team assignments, and location assignments instead of mandatory fixed job-title roles. |
| `FR-33` | Every dealership operational record, session, memory entry, and audit event shall be scoped to a tenant (`tenant_id`). A user from one dealership shall never access another dealership's records. |
| `FR-34` | AI agents shall run under dedicated identities with scoped capabilities and shall never impersonate a human user or approve their own restricted actions. |
| `FR-35` | Dealership owners and administrators shall be able to pause, resume, or restrict specific automation workflows and adjust allowed autonomy levels within platform safety limits. |

### 1.6 Customer Portal and Controlled Communications

| ID      | Requirement |
|:--------|:------------|
| `FR-36` | Customers shall be able to register, sign in, manage their profile and contact preferences, browse published available vehicles, save and compare vehicles, submit enquiries, view their own bookings and notifications, upload documents, and contact support. |
| `FR-37` | Customers shall access only their own records and dealership-published data. Internal lead scores, private notes, agent traces, staff records, and internal policies shall never be exposed to customers. |
| `FR-38` | Vehicle listings shall default to unpublished (`is_published = FALSE`) until explicitly published by dealership staff. |
| `FR-39` | Customer-facing AI shall answer only from published inventory and approved `customer_public` or `both` policy documents, and shall escalate requests involving discounts, financing promises, or missing evidence. |
| `FR-40` | Outbound customer messages shall pass through a provider-independent layer supporting official `whatsapp_business`, `email`, `sms`, and `in_app` providers, enforcing templates, customer consent, opt-outs, idempotency, delivery status, retry handling, and admin escalation. |

### 1.7 Assistant Interface, Voice, and Reporting

| ID      | Requirement |
|:--------|:------------|
| `FR-41` | Agent Savitar shall map natural-language and transcribed voice commands onto a fixed allowlist of structured commands and safe UI navigation events, never executing model-generated HTML, JavaScript, SQL, or shell commands. |
| `FR-42` | The backend shall stream workflow progress via Server-Sent Events (SSE) so clients can display active steps, findings, evidence references, proposals, and completion or failure states. |
| `FR-43` | Voice interaction shall use a provider-independent contract (supporting English and Hinglish) where voice transcripts never act as proof of identity and sensitive actions still require authenticated sessions and explicit confirmation. |
| `FR-44` | The platform shall maintain two levels of controlled memory (`session` and `business`), scoped by tenant and user, inspectable and soft-deletable, excluding secrets and hidden reasoning. |
| `FR-45` | Owner Command Centre and business report endpoints shall calculate operational KPIs (leads, conversion, ageing, test drives, task workload, pending proposals, and workflow health) deterministically using SQL, never via an LLM. |

## 2. Non-Functional Requirements

### 2.1 Security and Access Boundaries

| ID      | Requirement |
|:--------|:------------|
| `NFR-SEC-01` | The agent shall access business data through explicitly defined tools and shall not execute arbitrary SQL generated by the language model. |
| `NFR-SEC-02` | Sensitive agent-proposed business actions shall require human approval and backend validation before execution. |
| `NFR-SEC-03` | Secrets, credentials, and hidden model reasoning shall not be stored in agent traces or application logs. |
| `NFR-SEC-04` | Retrieved documents, customer messages, and lead notes shall be treated as untrusted content and shall not override tool permissions or business rules. |
| `NFR-SEC-05` | Tenant IDs supplied by untrusted clients shall never override the authenticated user's authorized tenant scope, and core child foreign keys enforce tenant match in MySQL. |
| `NFR-SEC-06` | Customer-facing AI and policy retrieval shall enforce audience boundaries (`customer_public` / `both` vs `internal`) in both vector search and authoritative MySQL queries. |

### 2.2 Reliability and Data Integrity

| ID      | Requirement |
|:--------|:------------|
| `NFR-REL-01` | Related business writes shall use database transactions so that a failed transaction does not leave partial changes. |
| `NFR-REL-02` | Duplicate requests, concurrent booking attempts, and physical double-checkouts shall be blocked using database constraints, idempotency keys, and deterministic row locking. |
| `NFR-REL-03` | A business action shall be reported as successful only after its transaction commits and its outcome is verified. |
| `NFR-REL-04` | Failure of an agent-specific dependency shall not unnecessarily disable database-backed workspace functions when their required dependencies remain available. |

### 2.3 Observability and Auditability

| ID      | Requirement |
|:--------|:------------|
| `NFR-OBS-01` | Agent execution records shall identify the relevant run, event sequence, outcome, and available error details. |
| `NFR-OBS-02` | Logs and traces shall contain concise, safe summaries rather than secrets or hidden model reasoning. |
| `NFR-OBS-03` | The system shall distinguish proposed, approved, rejected, failed, stale, and successfully executed actions wherever applicable. |
| `NFR-OBS-04` | Audit records shall clearly separate human actions, AI agent actions, and automated system jobs, carrying correlation and request identifiers. |

### 2.4 Maintainability and Architecture

| ID      | Requirement |
|:--------|:------------|
| `NFR-MNT-01` | The backend shall remain a modular monolith with clearly defined business capabilities and controlled dependencies. |
| `NFR-MNT-02` | Business validation and transaction logic shall reside in backend business services rather than being duplicated across API routes, agent prompts, and MCP tools. |
| `NFR-MNT-03` | The application shall use configuration for environment-specific settings and shall not require committed secrets. |
| `NFR-MNT-04` | Core business rules, tenant isolation, and critical failure paths shall be covered by automated tests. |
| `NFR-MNT-05` | Model providers, communication channels, and document storage adapters shall sit behind replaceable interfaces so local and cloud backends can be swapped without changing business rules. |

### 2.5 Usability and Demonstrability

| ID      | Requirement |
|:--------|:------------|
| `NFR-UX-01` | Responses shall present proposal evidence, approval decisions, and execution outcomes in a clear, structured form for review. |
| `NFR-UX-02` | Validation failures and booking conflicts shall provide a clear reason that helps the user decide what to do next. |
| `NFR-UX-03` | The project shall support a repeatable local setup using versioned migrations and documented verification steps. |

## 3. Scope

### Included in the backend

- **Dealership & SaaS foundation:** multi-tenant isolation, 5 primary identities, flexible permission sets, teams, branch locations, JWT/refresh-session auth, password resets, invitations, and audit logs.
- **CRM, inventory, tasks, and test drives:** prospects, leads, notes, duplicate checks, vehicles and media metadata, draft-first publishing, internal follow-up tasks, test-drive slots, concurrency-safe bookings, checkout/return tracking, and overdue alerts.
- **Customer portal & communications:** customer self-service REST APIs, saved/compared vehicles, document uploads with traversal-safe storage and SHA-256 verification, support conversations, and official provider-independent messaging (`whatsapp_business`, `email`, `sms`, `in_app`) with consent and opt-out enforcement.
- **Agent Savitar & RAG:** deterministic LangGraph workflows, read-only typed MCP server/client, capability registry, 3-level configurable autonomy with non-overridable safety floor, 2-level memory, restricted customer-facing AI, MySQL-authoritative policy versioning, ChromaDB v2 metadata filtering, and policy reconciliation/re-indexing.
- **Assistant contracts & BI:** allowlisted visual UI commands, 14-event SSE stream, English/Hinglish voice command contract, Owner Command Centre with workflow kill switches, deterministic SQL-backed KPI reports, and evaluation harnesses.

### Out of scope

- Payments, financing underwriting, insurance sales, and live DMS/ERP integrations.
- Unofficial WhatsApp automation, cold outreach, licence verification, gate passes, and GPS tracking.
- Always-on microphones or wake-word listeners.
- Frontend web screens (the backend exposes stable REST, SSE, UI-command, and voice contracts ready for a web client).
- Claims of live business ROI or live model accuracy before measured runs against real services and data.

## 4. Architecture

Idaten Ops uses a modular monolith architecture. All four experiences — the **Dealership Workspace**, **Customer Portal**, **Owner Command Centre**, and **Agent Savitar** — talk to one FastAPI backend and share one MySQL 8.0.19+ database. Modules are clear logical boundaries inside a single deployable application, not separate microservices.

Agent Savitar accesses business data through typed, read-only MCP tools and a fixed capability registry. It never generates arbitrary SQL or bypasses service-layer rules. Configurable autonomy controls decide whether a low-risk action executes directly under deterministic checks or waits for human approval inside the transactional approval service.

ChromaDB stores searchable vector representations tagged with `tenant_id`, `audience`, and provenance metadata. MySQL remains the single source of truth for policy status, effective dates, audience visibility, and chunk text; every retrieved candidate is re-verified against MySQL before becoming evidence.

### High-level Architecture

```mermaid
flowchart TB
    CUST["Customer"] --> PORTAL["Customer Portal API<br/>/api/v1/customer/*"]
    STAFF["Owner / Admin / Staff"] --> WS["Workspace, Owner & BI API<br/>/api/v1/*"]
    STAFF --> ASST["Savitar Command, SSE & Voice<br/>/api/v1/assistant/*"]

    subgraph APP["Idaten Ops Backend - Modular Monolith (FastAPI)"]
        PORTAL --> AUTH["Auth, 5 Identities,<br/>Permissions & Tenancy"]
        WS --> AUTH
        ASST --> AUTH

        AUTH --> SVC["Shared Business Services<br/>Dealerships, CRM, Inventory, Tasks,<br/>Test Drives, Comms, Reports, Audit"]
        SVC --> APPROVE["Approval & Execution Service"]

        ASST --> AGENT["LangGraph Workflow<br/>Agent Savitar + Capability Registry<br/>+ Autonomy Policy + 2-Level Memory"]
        AGENT <--> MCPCLIENT["MCP Client"]
        MCPCLIENT <--> MCPSERVER["MCP Server<br/>Typed Read-only Tools"]
        MCPSERVER --> SVC

        AGENT --> RAG["RAG Retrieval &<br/>MySQL Verification"]
        AGENT --> TRACE["Agent Run & Trace Recorder"]
        APPROVE --> SVC
    end

    SVC --> DB[("MySQL 8.0.19+<br/>45 InnoDB Tables")]
    TRACE --> DB

    RAG <--> VDB[("ChromaDB<br/>v2 Tenant + Audience Metadata")]
    DOCS["Policy Source Files"] --> INGEST["Parsing, Chunking &<br/>Embeddings Pipeline"]
    INGEST --> DB
    INGEST --> VDB

    AGENT <--> LLM["LLM Provider<br/>(Ollama / Configurable)"]
    SVC --> COMMS["Official Providers<br/>WhatsApp Cloud / SMTP TLS"]

    classDef user fill:#e8f0fe,stroke:#5478b8,color:#172b4d
    classDef agent fill:#f1e8ff,stroke:#8a63c7,color:#30204b
    classDef storage fill:#e5f4e8,stroke:#529568,color:#173d22
    class CUST,STAFF user
    class AGENT,MCPCLIENT,MCPSERVER,RAG,ASST agent
    class DB,VDB storage
```

### Lead recovery and test-drive workflow

```mermaid
flowchart TD
    A["Find Overdue Leads<br/>Using Business Rules"]
    B["Agent Savitar Investigates<br/>Lead History, Preferences, Inventory and SOPs"]
    C{"Is a Test Drive<br/>the Right Next Step?"}
    D["Propose Follow-up Task<br/>or Request Human Review"]
    E["Find Available Slots<br/>Check Vehicle, Salesperson and Opening Hours"]
    F{"Is a Suitable Slot Available?"}
    G["Propose Follow-up<br/>or Show Alternative Slots"]
    H["Show Recommendation and Evidence<br/>Wait for Human Approval"]
    I{"Approved?"}
    J["Record Rejection<br/>No Business Action Executed"]
    K["Recheck Lead, Vehicle and Slot<br/>Inside a Database Transaction"]
    L{"Still Available?"}
    M["Mark Proposal Stale<br/>Refresh Slots and Request Approval Again"]
    N["Create Test-Drive Booking<br/>Record Action and Trace"]
    O["Appointment Takes Place"]
    P["Staff Records Outcome<br/>and Confirms Vehicle Return"]
    Q{"Vehicle Confirmed Returned?"}
    R["Mark Vehicle Available<br/>If No Other Hold Exists"]
    S["Keep Vehicle Unavailable<br/>Raise Overdue-Return Alert"]

    A --> B --> C
    C -- "No" --> D --> H
    C -- "Yes" --> E --> F
    F -- "No" --> G --> H
    F -- "Yes" --> H
    H --> I
    I -- "No" --> J
    I -- "Yes" --> K --> L
    L -- "No" --> M --> H
    L -- "Yes" --> N --> O --> P --> Q
    Q -- "Yes" --> R
    Q -- "No" --> S
```

### Booking lifecycle and recorded outcomes

- `scheduled`: Appointment slot is reserved. Customer confirmation stays `not_recorded` until recorded.
- `checked_out`: Staff has recorded that the vehicle physically left for the test drive.
- `returned`: Staff has recorded the actual return time. The vehicle stays unavailable until return is recorded and no other hold applies.
- `completed`: Staff has recorded the outcome, and vehicle return is recorded where checkout occurred.
- `cancelled`: Booking was cancelled before checkout with a recorded reason.
- `no_show`: Staff explicitly recorded a no-show after the slot ended. The system never infers a no-show from elapsed time alone.

If a checked-out vehicle passes its expected return time, the system raises **Return overdue**. If a slot ends without a recorded outcome, it remains **Appointment outcome unresolved**.

## 5. Repository Structure

```text
IdatenOps/
├── apps/
│   ├── api/
│   │   ├── data/knowledge_base/    # Sample sales-procedure documents (RAG corpus)
│   │   ├── src/idatenops/
│   │   │   ├── main.py             # FastAPI app composition root
│   │   │   ├── api/                # Shared routes + versioned /api/v1/ routers
│   │   │   ├── auth/               # 5 identities, JWT/sessions, flexible permissions
│   │   │   ├── tenancy/            # Tenant context and FastAPI isolation guards
│   │   │   ├── dealerships/        # Tenants, settings, locations, teams
│   │   │   ├── leads/              # Prospects, leads, notes, activity history
│   │   │   ├── lead_recovery/      # Overdue-lead models and recovery helpers
│   │   │   ├── inventory/          # Models, listings, media, draft-first publishing
│   │   │   ├── follow_ups/         # Internal tasks and contact-permission rules
│   │   │   ├── test_drives/        # Slots, eligibility, bookings, checkout/return
│   │   │   ├── actions/            # Transactional human proposal approval service
│   │   │   ├── customer_portal/    # Self-service portal & safe document storage
│   │   │   ├── communications/     # Consent-aware official channel engine
│   │   │   ├── assistant/          # Allowlisted UI commands, SSE stream, voice contract
│   │   │   ├── owner/              # Owner Command Centre & workflow kill switches
│   │   │   ├── reports/            # Deterministic SQL-backed KPI reports
│   │   │   ├── agent/              # Agent Savitar, LangGraph, autonomy, memory, customer AI
│   │   │   ├── mcp/                # Read-only MCP server, client, and security guards
│   │   │   ├── knowledge/          # Ingestion, ChromaDB v2, retrieval, reconciliation
│   │   │   ├── audit/              # Audit events and safe agent trace recording
│   │   │   ├── evaluation/         # Savitar intelligence, workflow, and RAG eval suites
│   │   │   └── infrastructure/     # Settings, DB pool, LLM providers, logging, errors
│   │   └── tests/
│   │       ├── unit/               # Capability-mirrored unit & security tests
│   │       ├── integration/        # Live MySQL, Ollama, and MCP integration tests
│   │       └── evaluation/         # Fixed AI & RAG evaluation test suites
│   └── web/                        # Frontend workspace placeholder
├── db/
│   ├── schema/                     # Canonical 45-table IdatenOps_schema_complete.sql
│   └── migrations/                 # Reversible upgrade scripts (001–004 + rollbacks)
├── docs/
│   └── IdatenOps_Software_Design_Document.md
├── evaluation_datasets/            # Fixed JSON eval datasets for Savitar & RAG
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

## 6. Database and Vector Design

The canonical MySQL 8.0.19+ schema ([IdatenOps_schema_complete.sql](../db/schema/IdatenOps_schema_complete.sql)) contains **45 InnoDB tables** (`utf8mb4_0900_ai_ci`). All dealership operational tables carry `tenant_id NOT NULL` with composite tenant-aware unique keys and composite `(tenant_id, <fk>)` foreign keys on core business tables (`sales_leads`, `action_proposals`, `test_drive_bookings`, `follow_up_tasks`), while `vehicle_models` stays a shared global catalog with NULL-safe uniqueness. LangGraph's `PyMySQLSaver.setup()` creates its own checkpoint tables when live checkpointing is enabled.

```mermaid
erDiagram
    tenants ||--|| tenant_settings : "config"
    tenants ||--o{ retail_locations : "branches"
    tenants ||--o{ user_accounts : "identities"
    tenants ||--o{ team_members : "staff"
    tenants ||--o{ teams : "teams"
    tenants ||--o{ ai_agent_identities : "agents"
    tenants ||--o{ workflow_controls : "autonomy"
    tenants ||--o{ prospects : "buyers"
    tenants ||--o{ sales_leads : "leads"
    tenants ||--o{ vehicle_listings : "stock"
    vehicle_models ||--o{ vehicle_listings : "catalog"
    prospects ||--o{ sales_leads : "enquiries"
    sales_leads ||--o{ lead_activities : "timeline"
    sales_leads ||--o{ lead_notes : "notes"
    sales_leads ||--o{ follow_up_tasks : "tasks"
    sales_leads ||--o{ test_drive_bookings : "bookings"
    vehicle_listings ||--o{ test_drive_bookings : "vehicle"
    vehicle_listings ||--o{ vehicle_media : "media"
    test_drive_slots ||--o{ test_drive_bookings : "slot"
    agent_runs ||--o{ agent_run_events : "trace"
    agent_runs ||--o{ action_proposals : "proposals"
    action_proposals ||--o| follow_up_tasks : "executes"
    action_proposals ||--o| test_drive_bookings : "executes"
    policy_documents ||--o{ policy_chunks : "chunks"
    policy_documents ||--o{ policy_ingestion_jobs : "jobs"
    tenants ||--o{ vector_index_registry : "indexes"
    user_accounts ||--o{ support_conversations : "support"
    support_conversations ||--o{ support_messages : "messages"
    prospects ||--o{ communication_messages : "comms"
    user_accounts ||--o{ savitar_sessions : "sessions"
    tenants ||--o{ savitar_memory_entries : "memory"
    tenants ||--o{ audit_logs : "audit"
```

| Domain | Tables | What they store |
| --- | --- | --- |
| **Tenancy & Governance** | `tenants`, `tenant_settings`, `retail_locations`, `team_members`, `workflow_controls` | Dealership accounts, operating rules, branches, staff records, and automation kill switches. |
| **Identity & Permissions** | `user_accounts`, `permission_sets`, `permission_set_grants`, `user_permission_sets`, `user_permission_grants`, `teams`, `team_assignments`, `user_location_assignments`, `user_sessions`, `user_invitations`, `password_reset_tokens`, `ai_agent_identities` | Five primary identities, flexible permission sets, sessions, invites, resets, and dedicated AI agent identities. |
| **CRM & Inventory** | `prospects`, `sales_leads`, `lead_activities`, `lead_notes`, `vehicle_models`, `vehicle_listings`, `vehicle_media` | Buyers, enquiries, activity timelines, private notes, global vehicle catalog, stock units (draft-first `is_published`), and media metadata. |
| **Tasks & Test Drives** | `follow_up_tasks`, `test_drive_slots`, `test_drive_bookings` | Internal follow-up work items, branch slots, concurrency-safe bookings, checkout/return times, and reschedule links. |
| **Agent Savitar & Memory** | `agent_runs`, `agent_run_events`, `action_proposals`, `savitar_sessions`, `savitar_memory_entries` | Observable run traces, structured proposals with evidence/citations, expiry/idempotency, and tenant+user-scoped memory. |
| **Knowledge & Vector Index** | `policy_documents`, `policy_chunks`, `policy_ingestion_jobs`, `vector_index_registry` | Authoritative policies with `audience` (`internal` / `customer_public` / `both`), chunk text, page provenance, embedding model/dimensions, and Chroma collection tracking. |
| **Customer Portal & Comms** | `customer_saved_vehicles`, `customer_documents`, `support_conversations`, `support_messages`, `communication_templates`, `communication_opt_outs`, `communication_messages`, `notifications` | Self-service saved cars, verified document metadata, support threads, templates, consent opt-outs, delivery logs, and in-app notifications. |
| **Audit** | `audit_logs` | Human, AI agent, and system actions with target, actor/requesting/agent attribution, validation result, approval reference, and correlation UUID. |

### ChromaDB vector metadata schema (v2)

Every policy chunk vector in ChromaDB stores: `metadata_schema_version` (`2`), `tenant_id`, `audience` (`internal` | `customer_public` | `both`), `policy_chunk_id`, `policy_document_id`, `document_code`, `version_label`, and optional `embedding_model`, `section_title`, `page_start`, and `page_end`. Deterministic vector IDs include `tenant_id` so two tenants uploading identical documents never collide.

### Data integrity and storage rules

- All event timestamps are stored in UTC; appointment times display in the branch location's time zone.
- Generated unique keys on `test_drive_bookings` guard against duplicate active vehicle/slot reservations, duplicate active staff/slot reservations, and simultaneous physical double-checkouts (`checked_out_vehicle_key`). Time-range overlap is checked under deterministic row locking (`lead` → `slot` → `listing` → `staff`) inside the booking transaction.
- `user_accounts` scopes email uniqueness per tenant via `tenant_scope_key` (`COALESCE(tenant_id, 0)`), enforces mutually exclusive `UNIQUE` links to `team_members` / `prospects`, and stores optional `phone_e164`. `prospects` stores optional `email` and `phone_e164` for official messaging and duplicate detection.
- `action_proposals` supports `create_follow_up_task`, `book_test_drive`, and `send_communication` (linked to `communication_messages.source_proposal_id`), and enforces `decided_by_user_id IS NOT NULL` for human `approved` / `rejected` decisions.
- `savitar_memory_entries`, `permission_sets`, and `vehicle_models` use MySQL 8 generated columns so uniqueness holds cleanly even when optional columns are `NULL`.
- `vehicle_listings.is_published` defaults to `FALSE` so incomplete or uninspected stock never appears on the customer portal.
- MySQL is the source of truth for policy content, audience, approval status, and dates. ChromaDB is strictly a retrieval index; every hit is re-verified against MySQL before becoming evidence.

## 7. Safety and Failure Handling

### Tenant isolation and access control

- Protected routes authenticate the caller and derive `tenant_id` from the verified session/token — never from an untrusted header alone.
- Every operational query, memory entry, communication log, and policy retrieval filters by `tenant_id`.
- Customer endpoints restrict access strictly to the customer's own records and published dealership data.
- `CustomerAIAssistant` permits only `customer_public` and `both` policy audiences, enforced in both ChromaDB filters and authoritative MySQL re-checks.

### Data consistency and test-drive lifecycle

- Proposal execution rechecks lead status, contact permission, vehicle condition/availability, slot, staff assignment, and current approved policy citations inside one transaction.
- Repeated requests with the same idempotency key never create duplicate tasks, bookings, proposals, or outbound messages.
- A vehicle stays unavailable after checkout until staff records its actual return. Overdue returns raise an alert; unresolved appointments are never auto-marked as no-shows.

### Autonomy, AI boundaries, and dependency failures

- Three configurable autonomy levels govern workflows within non-overridable platform safety limits. AI agents cannot approve their own restricted actions or disable security controls.
- Outbound messaging runs only on approved official channels (`whatsapp_business`, `email`, `sms`, `in_app`) when consent passes and no opt-out exists.
- Model, MCP, database, and vector search failures are recorded with safe error codes (no secrets, raw customer notes, or hidden chain-of-thought). Missing evidence is reported honestly rather than invented.
- Database-backed APIs remain usable when optional LLM, embedding, or messaging providers are unavailable.
