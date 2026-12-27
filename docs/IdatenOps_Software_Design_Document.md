# IdatenOps

## Software Design Document

**Product:** AI-Powered Dealership Management Platform for Pre-Owned Automotive Retail  
**Tagline:** Recover missed leads. Make every next step count.

## Introduction

### Purpose

IdatenOps is a multi-tenant software platform built to manage and improve the daily operations of pre-owned car dealerships. It connects dealership staff, customers, business owners, operational data, and AI-driven workflows through one shared platform.

The system brings customer management, lead tracking, vehicle inventory, sales activities, test-drive scheduling, customer communication, business reporting, and AI-assisted operations into a single environment.

At the centre of its AI capabilities is **Agent Savitar**, an intelligent dealership operations agent. Savitar understands natural-language requests, studies business records, retrieves approved procedures, identifies useful next steps, and carries out permitted tasks through controlled backend services.

IdatenOps is designed around four connected product areas:

1. **Dealership Workspace:** The main work area for dealership owners, administrators, managers, and staff. It supports daily sales and dealership operations.
2. **Customer Portal:** A customer-facing area for account management, vehicle discovery, enquiries, saved vehicles, bookings, documents, notifications, and support.
3. **Owner Command Centre:** A business control area for owners and authorized managers. It provides operational reports, performance insights, workflow controls, and oversight of AI activity.
4. **Agent Savitar:** The AI operating agent that helps users understand business data, complete tasks, investigate issues, and manage approved workflows through text and voice.

These areas use shared business services and a common data layer. Access to each feature depends on the user's identity, permissions, dealership, and assigned location.

### Product Goals

IdatenOps aims to:

- Bring core dealership operations into one connected system.
- Reduce missed enquiries and delayed lead follow-ups.
- Help staff manage buyers, vehicles, tasks, and test drives with fewer manual steps.
- Give customers a clear way to discover vehicles and interact with dealerships.
- Give owners a reliable view of business activity and team performance.
- Use AI to turn natural-language requests into useful, controlled business actions.
- Keep business records accurate through backend validation and database transactions.
- Protect customer and dealership data through strict tenant isolation and access controls.
- Support multiple dealerships, branches, teams, and staff permission sets.
- Provide a foundation for new workflows, service integrations, and AI capabilities.

### Intended Readers

This document is intended for software developers, system architects, product owners, security reviewers, QA engineers, technical partners, and others who need to understand how IdatenOps is designed and how its parts work together.

It describes the product, system architecture, functional requirements, data model, runtime workflows, security controls, integrations, and operational design.

### Core Design Principles

- **One shared source of truth:** MySQL stores authoritative business records. All product areas use the same validated business services and data rules.
- **Tenant isolation by design:** Every dealership's operational data is scoped to its tenant. Users can access only the records allowed by their identity and permissions.
- **Backend-owned business rules:** The backend controls permissions, validation, transactions, booking rules, communication consent, and action execution. Frontend code and AI models cannot override these rules.
- **Controlled AI execution:** Savitar can reason about business tasks, but it can act only through registered capabilities and approved backend workflows.
- **Human control over sensitive actions:** Actions that need human review must be approved by an authorized user before execution. Approval never removes the need for fresh backend validation.
- **Reliable business records:** Important changes must be validated, committed, and recorded. A proposal is never treated as a completed action.
- **Replaceable external services:** Model providers, communication providers, embedding services, and storage adapters should be replaceable without changing core business rules.
- **Clear operational visibility:** Users and administrators should be able to understand important workflow states, action outcomes, failures, and audit history.

### Product Terminology

| Term | Meaning |
| :--- | :--- |
| Tenant | A dealership account and its isolated business data. |
| Retail location | A branch or physical operating location belonging to a dealership. |
| Prospect | A person or business that may become a customer. |
| Lead | A recorded sales enquiry or opportunity linked to a prospect. |
| Follow-up task | An internal task assigned to a staff member. It does not place a call or send a message by itself. |
| Test-drive slot | A time window that can be assigned to an eligible vehicle and salesperson. |
| Booking | A confirmed reservation for a test drive. |
| Action proposal | A structured request for a business action that has not yet been executed. |
| Agent run | One execution of a Savitar workflow. |
| Agent trace | The recorded sequence of events, tool calls, decisions, and outcomes during an agent run. |
| Policy document | An approved business procedure or rule used to guide staff and AI workflows. |
| Autonomy level | The configured level of freedom granted to an AI workflow within platform safety rules. |
| MCP tool | A controlled interface through which an AI workflow can request a backend operation. |

## 1. Functional Requirements

### 1.1 Lead Recovery Requirements

| ID      | Requirement                                                                                                                                               |
| :------ | :-------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `FR-01` | The system shall identify open leads whose follow-up deadlines have passed using deterministic business rules.                                            |
| `FR-02` | Agent Savitar shall investigate eligible leads using lead history, contact permissions, existing tasks, inventory records, and relevant sales procedures. |
| `FR-03` | The agent shall propose an internal follow-up task or a test-drive booking supported by recorded evidence.                                                |
| `FR-04` | Each proposal shall include its supporting facts and applicable procedure references.                                                                     |
| `FR-05` | An authorized dealership user shall be able to approve or reject every agent-proposed action that requires human review.                                  |
| `FR-06` | The backend shall revalidate the relevant business records before executing an approved action.                                                           |
| `FR-07` | The system shall reject stale or conflicting proposals and display the reason.                                                                            |
| `FR-08` | The system shall record action outcomes and associate them with the relevant agent trace.                                                                 |
| `FR-09` | Staff shall be able to record real-world outcomes that the system cannot independently verify.                                                            |

### 1.2 Test-Drive Booking Requirements

| ID      | Requirement                                                                                                                                                             |
| :------ | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `FR-10` | The system shall allow authorized staff to create a test-drive booking manually using the same business validation rules as agent-proposed bookings.                    |
| `FR-11` | The system shall permit a test-drive proposal only when recorded inbound activity clearly establishes the buyer's request.                                              |
| `FR-12` | The system shall require contact permission to be `permitted` before proposing a test-drive booking.                                                                    |
| `FR-13` | The system shall validate the vehicle's location, availability, and inspection status, as well as the salesperson's eligibility and location, before booking.           |
| `FR-14` | The system shall validate slot availability when displaying slots and recheck it when an approved booking is executed.                                                  |
| `FR-15` | The system shall prevent duplicate bookings and conflicting reservations, including concurrent booking attempts.                                                        |
| `FR-16` | The system shall reserve a slot only after successful approval and validation.                                                                                          |
| `FR-17` | The system shall support the booking states `scheduled`, `checked_out`, `returned`, `completed`, `cancelled`, and `no_show`, subject to the documented lifecycle rules. |
| `FR-18` | The system shall keep a checked-out vehicle unavailable until staff records its actual return and no other hold applies.                                                |
| `FR-19` | The system shall display an overdue-return alert when a checked-out vehicle passes its expected return time.                                                            |
| `FR-20` | The system shall display an unresolved appointment outcome when a slot ends without a recorded outcome, without automatically inferring a no-show.                      |
| `FR-21` | The system shall retain customer-confirmation status as `not_recorded` until staff records a confirmation outcome.                                                      |

### 1.3 Agent Trace, Activity, and Audit Requirements

| ID      | Requirement                                                                                                                                                         |
| :------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `FR-22` | The system shall record observable agent execution events, including tool calls, retrieval results, decisions, failures, and action outcomes.                       |
| `FR-23` | The system shall associate proposals and their execution outcomes with the relevant agent run and trace.                                                            |
| `FR-24` | The system shall record approvals, rejections, and important business changes with their actor identity (`human`, `ai_agent`, or `system`), outcome, and timestamp. |
| `FR-25` | The system shall distinguish proposed actions from actions that were actually executed.                                                                             |

### 1.4 Knowledge and Failure Handling Requirements

| ID      | Requirement                                                                                                                                                                     |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `FR-26` | The agent shall retrieve relevant sales-procedure evidence and provide source references with recommendations when suitable evidence is available.                              |
| `FR-27` | The system shall report when suitable procedure evidence cannot be found rather than inventing a policy or citation.                                                            |
| `FR-28` | The system shall record relevant model, MCP, database, and retrieval failures in the agent trace when the trace service remains available.                                      |
| `FR-29` | The system shall prevent failed validation or execution from being reported as a successful business action.                                                                    |
| `FR-30` | The system shall keep database-backed workspace functions usable when agent-specific dependencies fail, provided the database and required backend components remain available. |

### 1.5 Accounts, Permissions, and Multi-Tenancy

| ID      | Requirement                                                                                                                                                                                        |
| :------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `FR-31` | The platform shall support five primary identity types: `platform_admin`, `dealership_owner`, `dealership_admin`, `customer`, and `ai_agent` / `system`.                                           |
| `FR-32` | Dealership employees shall receive flexible permission sets, team assignments, and location assignments instead of mandatory fixed job-title roles.                                                |
| `FR-33` | Every dealership operational record, session, memory entry, and audit event shall be scoped to a tenant (`tenant_id`). A user from one dealership shall never access another dealership's records. |
| `FR-34` | AI agents shall run under dedicated identities with scoped capabilities and shall never impersonate a human user or approve their own restricted actions.                                          |
| `FR-35` | Dealership owners and administrators shall be able to pause, resume, or restrict specific automation workflows and adjust allowed autonomy levels within platform safety limits.                   |

### 1.6 Customer Portal and Controlled Communications

| ID      | Requirement                                                                                                                                                                                                                                                                      |
| :------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `FR-36` | Customers shall be able to register, sign in, manage their profile and contact preferences, browse published available vehicles, save and compare vehicles, submit enquiries, view their own bookings and notifications, upload documents, and contact support.                  |
| `FR-37` | Customers shall access only their own records and dealership-published data. Internal lead scores, private notes, agent traces, staff records, and internal policies shall never be exposed to customers.                                                                        |
| `FR-38` | Vehicle listings shall default to unpublished (`is_published = FALSE`) until explicitly published by dealership staff.                                                                                                                                                           |
| `FR-39` | Customer-facing AI shall answer only from published inventory and approved `customer_public` or `both` policy documents, and shall escalate requests involving discounts, financing promises, or missing evidence.                                                               |
| `FR-40` | Outbound customer messages shall pass through a provider-independent layer supporting official `whatsapp_business`, `email`, `sms`, and `in_app` providers, enforcing templates, customer consent, opt-outs, idempotency, delivery status, retry handling, and admin escalation. |

### 1.7 Assistant Interface, Voice, and Reporting

| ID      | Requirement                                                                                                                                                                                                                                |
| :------ | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `FR-41` | Agent Savitar shall map natural-language and transcribed voice commands onto a fixed allowlist of structured commands and safe UI navigation events, never executing model-generated HTML, JavaScript, SQL, or shell commands.             |
| `FR-42` | The backend shall stream workflow progress via Server-Sent Events (SSE) so clients can display active steps, findings, evidence references, proposals, and completion or failure states.                                                   |
| `FR-43` | Voice interaction shall use a provider-independent contract (supporting English and Hinglish) where voice transcripts never act as proof of identity and sensitive actions still require authenticated sessions and explicit confirmation. |
| `FR-44` | The platform shall maintain two levels of controlled memory (`session` and `business`), scoped by tenant and user, inspectable and soft-deletable, excluding secrets and hidden reasoning.                                                 |
| `FR-45` | Owner Command Centre and business report endpoints shall calculate operational KPIs (leads, conversion, ageing, test drives, task workload, pending proposals, and workflow health) deterministically using SQL, never via an LLM.         |
| `FR-46` | The platform shall provide the Dealership Workspace, Customer Portal, Owner Command Centre, and Agent Savitar as connected product areas using shared business services and tenant-scoped data.                                       |
| `FR-47` | The platform shall provide authorized users with a clear view of Agent Savitar's active workflows, pending approvals, completed actions, and failed actions.                                                                           |
| `FR-48` | The platform shall allow authorized dealership users to pause, resume, and restrict supported AI workflows without disabling unrelated dealership operations.                                                                          |
| `FR-49` | The platform shall provide a clear explanation when an AI request cannot be completed because of missing permissions, missing evidence, invalid business data, or unavailable services.                                                |
| `FR-50` | The platform shall support correlation of user requests, agent runs, backend operations, approvals, and audit records through shared request and trace identifiers.                                                                    |

## 2. Non-Functional Requirements

### 2.1 Security and Access Boundaries

| ID           | Requirement                                                                                                                                                                 |
| :----------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `NFR-SEC-01` | The agent shall access business data through explicitly defined tools and shall not execute arbitrary SQL generated by the language model.                                  |
| `NFR-SEC-02` | Sensitive agent-proposed business actions shall require human approval and backend validation before execution.                                                             |
| `NFR-SEC-03` | Secrets, credentials, and hidden model reasoning shall not be stored in agent traces or application logs.                                                                   |
| `NFR-SEC-04` | Retrieved documents, customer messages, and lead notes shall be treated as untrusted content and shall not override tool permissions or business rules.                     |
| `NFR-SEC-05` | Tenant IDs supplied by untrusted clients shall never override the authenticated user's authorized tenant scope, and core child foreign keys enforce tenant match in MySQL.  |
| `NFR-SEC-06` | Customer-facing AI and policy retrieval shall enforce audience boundaries (`customer_public` / `both` vs `internal`) in both vector search and authoritative MySQL queries. |

### 2.2 Reliability and Data Integrity

| ID           | Requirement                                                                                                                                                                  |
| :----------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `NFR-REL-01` | Related business writes shall use database transactions so that a failed transaction does not leave partial changes.                                                         |
| `NFR-REL-02` | Duplicate requests, concurrent booking attempts, and physical double-checkouts shall be blocked using database constraints, idempotency keys, and deterministic row locking. |
| `NFR-REL-03` | A business action shall be reported as successful only after its transaction commits and its outcome is verified.                                                            |
| `NFR-REL-04` | Failure of an agent-specific dependency shall not unnecessarily disable database-backed workspace functions when their required dependencies remain available.               |

### 2.3 Observability and Auditability

| ID           | Requirement                                                                                                                                    |
| :----------- | :--------------------------------------------------------------------------------------------------------------------------------------------- |
| `NFR-OBS-01` | Agent execution records shall identify the relevant run, event sequence, outcome, and available error details.                                 |
| `NFR-OBS-02` | Logs and traces shall contain concise, safe summaries rather than secrets or hidden model reasoning.                                           |
| `NFR-OBS-03` | The system shall distinguish proposed, approved, rejected, failed, stale, and successfully executed actions wherever applicable.               |
| `NFR-OBS-04` | Audit records shall clearly separate human actions, AI agent actions, and automated system jobs, carrying correlation and request identifiers. |

### 2.4 Maintainability and Architecture

| ID           | Requirement                                                                                                                                                                                |
| :----------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `NFR-MNT-01` | The backend shall remain a modular monolith with clearly defined business capabilities and controlled dependencies.                                                                        |
| `NFR-MNT-02` | Business validation and transaction logic shall reside in backend business services rather than being duplicated across API routes, agent prompts, and MCP tools.                          |
| `NFR-MNT-03` | The application shall use configuration for environment-specific settings and shall not require committed secrets.                                                                         |
| `NFR-MNT-04` | Core business rules, tenant isolation, and critical failure paths shall be covered by automated tests.                                                                                     |
| `NFR-MNT-05` | Model providers, communication channels, and document storage adapters shall sit behind replaceable interfaces so local and cloud backends can be swapped without changing business rules. |

### 2.5 Performance and Scalability

| ID            | Requirement |
| :------------ | :---------- |
| `NFR-PERF-01` | API response times shall remain suitable for interactive business operations under the expected workload. |
| `NFR-PERF-02` | Database queries shall use suitable indexes, bounded result sets, and pagination for large collections. |
| `NFR-PERF-03` | Long-running AI workflows, document processing, and external provider operations shall not unnecessarily block normal API requests. |
| `NFR-PERF-04` | The system shall apply timeouts and bounded retries to external service calls. |
| `NFR-PERF-05` | The system shall support growth in tenants, users, branches, business records, and agent activity without weakening tenant isolation. |
| `NFR-PERF-06` | Resource-heavy operations shall use defined limits for request size, processing time, concurrency, and stored data. |

### 2.6 Usability and Accessibility

| ID          | Requirement |
| :---------- | :---------- |
| `NFR-UX-01` | The interface shall present business records, workflow states, approvals, and action outcomes in a clear and consistent manner. |
| `NFR-UX-02` | Validation failures and booking conflicts shall provide clear reasons and useful next steps. |
| `NFR-UX-03` | Important actions shall provide visible confirmation of their current state and final outcome. |
| `NFR-UX-04` | The interface shall support clear navigation across the Dealership Workspace, Customer Portal, Owner Command Centre, and Agent Savitar. |
| `NFR-UX-05` | Voice and text interaction shall provide clear feedback when a command is understood, rejected, awaiting approval, or completed. |
| `NFR-UX-06` | The interface shall use accessible labels, readable text, clear status indicators, and keyboard-friendly controls. |
| `NFR-UX-07` | Users shall not be required to understand internal AI, database, or workflow details to complete normal business tasks. |

## 3. Product Scope

### 3.1 Dealership Workspace

The Dealership Workspace is the main operating area for dealership owners, administrators, managers, and staff. It covers:

- Dealership accounts, branches, teams, staff, and permission management.
- Customer and prospect records.
- Lead creation, assignment, tracking, notes, and activity history.
- Lead ageing, follow-up deadlines, and recovery workflows.
- Vehicle records, specifications, stock status, media, and listing publication.
- Internal follow-up tasks and staff workload.
- Test-drive slots, salesperson eligibility, bookings, vehicle checkout, and return tracking.
- Customer communication history and consent controls.
- Notifications, support workflows, and operational activity.
- Agent Savitar access based on the user's permissions.

### 3.2 Customer Portal

The Customer Portal provides a secure way for buyers to interact with a dealership. It covers:

- Customer registration, sign-in, and profile management.
- Browsing published and available vehicles.
- Vehicle search, saved vehicles, and comparisons.
- Submitting enquiries to dealerships.
- Viewing personal test-drive bookings and notifications.
- Managing contact preferences.
- Uploading and viewing permitted customer documents.
- Contacting dealership support.
- Receiving approved updates through supported communication channels.

Customers can access only their own records and information that the dealership has made available to them.

### 3.3 Owner Command Centre

The Owner Command Centre gives dealership owners and authorized managers a central view of business performance and operational control. It covers:

- Lead volume, lead ageing, and follow-up performance.
- Lead conversion and sales activity reports.
- Inventory and vehicle availability summaries.
- Test-drive activity and booking outcomes.
- Staff workload and task completion.
- Pending AI proposals and approval activity.
- Agent workflow health and execution outcomes.
- Workflow pause, resume, and autonomy controls.
- Audit history and important business events.

Business KPIs are calculated through deterministic backend queries and business rules. An LLM is not used to calculate authoritative business figures.

### 3.4 Agent Savitar

Agent Savitar is the AI operating agent of IdatenOps. It provides a natural-language interface to approved dealership information and business workflows. Its responsibilities include:

- Understanding text and voice commands from authenticated users.
- Resolving the user's intent and checking the user's permissions.
- Retrieving relevant dealership records and approved procedures.
- Investigating overdue leads and identifying useful next steps.
- Checking vehicle, staff, branch, and booking availability.
- Preparing structured action proposals with supporting evidence.
- Executing permitted low-risk actions within configured limits.
- Sending sensitive actions through the required approval process.
- Reporting progress, results, errors, and reasons for blocked actions.
- Helping users navigate supported areas of the platform.
- Answering customer questions using only approved customer-facing information.

Savitar does not own business data or business rules. It requests operations through controlled backend capabilities. The backend remains responsible for permissions, validation, transactions, and final outcomes.

### 3.5 Shared Platform Services

All four product areas use common platform services:

- Authentication and session management.
- Tenant isolation and permission checks.
- Dealership, branch, and team management.
- Business data services.
- Action approval and execution.
- Notifications and communications.
- Agent workflow execution and tracing.
- Knowledge ingestion and retrieval.
- Audit logging and reporting.
- File and document handling.
- External provider adapters.

### 3.6 External Service Boundaries

The platform connects with external services through defined interfaces:

- Language model providers.
- Embedding providers.
- Official messaging providers (`whatsapp_business`, `email`, `sms`, `in_app`).
- Voice transcription and speech services.
- Document and file storage services.

External providers do not own IdatenOps business rules. Provider responses are treated as external input and validated before use.

Payments, loan underwriting, insurance processing, vehicle registration checks, GPS tracking, and direct DMS/ERP operations are not part of the core platform scope unless added through a separately defined integration.

## 4. System Architecture

### 4.1 Architectural Overview

IdatenOps follows a modular monolith architecture. Its business capabilities are separated into well-defined modules within one FastAPI backend application sharing a MySQL 8.0.19+ database and supporting services for AI workflows, knowledge retrieval, file handling, and external communication.

All four product areas — Dealership Workspace, Customer Portal, Owner Command Centre, and Agent Savitar — connect to this shared backend. This keeps business rules and data access in one controlled system and avoids unnecessary service-to-service calls while preserving clear module boundaries.

### 4.2 Main Architecture Layers

1. **Client Layer:** The user-facing product areas. Clients present data, accept input, display workflow progress and results, and communicate with the backend through authenticated APIs and supported streaming or voice interfaces.
2. **API and Access Layer:** Handles request validation, authentication and session checks, tenant context resolution, permission checks, API versioning (`/api/v1/*`), request identifiers and correlation, response formatting, and rate/request controls where configured. It delegates business logic to business services.
3. **Business Service Layer:** Holds the authoritative rules for dealerships, branches, staff, permissions, prospects, leads, inventory, follow-up tasks, test-drive slots and bookings, customer portal operations, communications and consent, action approval and execution, reports, and audit records. Business services validate data and control database transactions.
4. **AI and Workflow Layer:** Runs Agent Savitar via LangGraph workflow orchestration, intent handling and planning, capability registration, autonomy policy checks, read-only typed MCP tool access, knowledge retrieval, session and business memory, agent run events/traces, and human approval hand-offs. It cannot bypass the business service layer.
5. **Data Layer:** MySQL stores authoritative business records and policy data. ChromaDB stores vector representations for semantic search (never as authority for business decisions). File storage holds permitted documents and media. LangGraph checkpoint storage supports workflow state where enabled.
6. **External Integration Layer:** Connects to model, embedding, communication, voice, and storage providers through controlled adapters. All external responses are validated before affecting business workflows.

### 4.3 System Context

```mermaid
flowchart TB
    OWNER["Dealership Owner"]
    STAFF["Dealership Staff"]
    CUSTOMER["Customer"]

    subgraph PRODUCT["IdatenOps Product Areas"]
        WORKSPACE["Dealership Workspace"]
        PORTAL["Customer Portal"]
        COMMAND["Owner Command Centre"]
        SAVITAR["Agent Savitar"]
    end

    subgraph BACKEND["IdatenOps Backend (FastAPI Modular Monolith)"]
        API["FastAPI API Layer"]
        AUTH["Authentication and Tenant Access"]
        BUSINESS["Business Services"]
        AGENT["AI Workflow Engine (LangGraph + MCP)"]
        APPROVAL["Approval and Execution"]
        KNOWLEDGE["Knowledge Retrieval"]
        AUDIT["Audit and Agent Trace"]
    end

    MYSQL[("MySQL 8.0.19+")]
    CHROMA[("ChromaDB")]
    FILES[("Document and Media Storage")]

    LLM["LLM Provider"]
    MSG["Communication Providers"]
    VOICE["Voice Services"]

    OWNER --> WORKSPACE
    OWNER --> COMMAND
    STAFF --> WORKSPACE
    STAFF --> SAVITAR
    CUSTOMER --> PORTAL

    WORKSPACE --> API
    PORTAL --> API
    COMMAND --> API
    SAVITAR --> API

    API --> AUTH
    AUTH --> BUSINESS
    AUTH --> AGENT

    AGENT --> KNOWLEDGE
    AGENT --> APPROVAL
    APPROVAL --> BUSINESS
    BUSINESS --> MYSQL
    AUDIT --> MYSQL

    KNOWLEDGE --> MYSQL
    KNOWLEDGE --> CHROMA
    BUSINESS --> FILES

    AGENT <--> LLM
    AGENT <--> VOICE
    BUSINESS <--> MSG

    AGENT --> AUDIT
    APPROVAL --> AUDIT
    BUSINESS --> AUDIT
```

### 4.4 Backend Module Boundaries

Each backend module owns a defined business responsibility and calls other modules through defined service interfaces rather than directly modifying another module's data.

| Module | Responsibility |
| :--- | :--- |
| `auth` | User authentication, sessions, identity handling, and permission checks. |
| `tenancy` | Resolves and enforces tenant context for protected operations. |
| `dealerships` | Dealership accounts, settings, branches, teams, and staff assignments. |
| `leads` | Prospects, sales leads, notes, and activity history. |
| `lead_recovery` | Lead ageing, overdue detection, and recovery-related rules. |
| `inventory` | Vehicle records, specifications, stock status, media, and listing publication. |
| `follow_ups` | Internal tasks, assignments, and contact-permission rules. |
| `test_drives` | Slot management, eligibility, bookings, checkout, return, and appointment outcomes. |
| `actions` | Structured action proposals, approval decisions, validation, and execution. |
| `customer_portal` | Customer-facing records, saved vehicles, documents, and support. |
| `communications` | Consent-aware messages, templates, provider adapters, and delivery status. |
| `assistant` | Assistant APIs, voice contracts, UI commands, and progress streaming. |
| `owner` | Owner controls, workflow settings, and operational oversight. |
| `reports` | SQL-backed business reports and KPI calculations. |
| `agent` | Savitar workflows, autonomy rules, capabilities, and memory. |
| `mcp` | Controlled read-only tool interfaces for agent access to backend operations. |
| `knowledge` | Policy ingestion, chunking, embeddings, retrieval, and index reconciliation. |
| `audit` | Audit events, agent traces, and action history. |
| `evaluation` | Automated evaluation of agent, workflow, and retrieval behaviour. |
| `infrastructure` | Database access, application settings, providers, logging, and shared infrastructure. |

### 4.5 Request Processing Flow

A standard user request follows this path:

1. The client sends an authenticated API request.
2. The API validates the request and resolves the user's identity.
3. The backend derives the authorized tenant and checks permissions.
4. The relevant business service validates business rules and reads or updates records.
5. MySQL commits the transaction when a write succeeds.
6. The backend records the result and relevant audit information.
7. The API returns a structured response to the client.

For an AI request, the agent workflow executes between access validation and the business operation without replacing authorization or service-layer validation.

```mermaid
sequenceDiagram
    actor User
    participant Client
    participant API as FastAPI
    participant Auth as Auth and Tenancy
    participant Service as Business Service
    participant DB as MySQL
    participant Audit

    User->>Client: Submit request
    Client->>API: Authenticated API request
    API->>Auth: Verify identity and tenant
    Auth-->>API: Authorized context
    API->>Service: Validated request
    Service->>DB: Read or write records
    DB-->>Service: Query or transaction result
    Service->>Audit: Record important event
    Service-->>API: Business result
    API-->>Client: Structured response
    Client-->>User: Display result
```

### 4.6 Agent Savitar Architecture

Agent Savitar uses LangGraph to orchestrate multi-step tasks through controlled decision paths:

- **Request and intent handling:** Understands text or voice requests and identifies the task.
- **Context gathering:** Loads relevant user, tenant, lead, inventory, booking, and workflow data through approved tools.
- **Knowledge retrieval:** Searches approved policy documents and verifies candidates against MySQL.
- **Planning and decision logic:** Selects the next valid step based on evidence, business rules, and autonomy settings.
- **Capability registry:** Defines permitted operations, input contracts, and access limits.
- **Autonomy policy:** Determines whether an action can execute automatically or must wait for human approval within non-overridable safety limits.
- **MCP access:** Provides a typed, controlled interface between the agent and backend capabilities.
- **Approval and execution:** Routes restricted actions through approval and executes approved actions via business services.
- **Memory:** Stores permitted session and business context within tenant and user boundaries.
- **Trace recording:** Records workflow events, tool calls, decisions, errors, and action outcomes.

The model proposes or selects an operation; the backend decides whether it is allowed and executes it.

### 4.7 Agent Action Lifecycle

1. **Request:** An authenticated user submits a command to Savitar.
2. **Authorization:** The backend verifies identity, tenant, and permissions.
3. **Investigation:** Savitar gathers relevant records and approved knowledge.
4. **Decision:** The workflow selects a registered capability and prepares a structured action.
5. **Policy check:** The backend checks capability rules and autonomy settings.
6. **Approval:** If human review is required, the action waits for an authorized decision.
7. **Revalidation:** Before execution, the backend rechecks current data and permissions.
8. **Execution:** The business service executes the operation inside a database transaction.
9. **Recording:** The outcome is recorded and linked to the agent run and audit history.
10. **Response:** Savitar reports the actual outcome to the user.

Approval is permission to attempt an action, not a guarantee of success; if data changes beforehand, the backend rejects the stale action.

```mermaid
flowchart TD
    A["User Command"] --> B["Authenticate and Resolve Tenant"]
    B --> C["Check User Permissions"]
    C --> D["Gather Business Context"]
    D --> E["Retrieve Approved Knowledge"]
    E --> F["Select Registered Capability"]
    F --> G["Apply Autonomy and Safety Rules"]
    G --> H{"Human Approval Required?"}
    H -- "Yes" --> I["Create Pending Proposal"]
    I --> J{"Authorized User Approves?"}
    J -- "No" --> K["Record Rejection"]
    J -- "Yes" --> L["Revalidate Current Data"]
    H -- "No" --> L
    L --> M{"Validation Passed?"}
    M -- "No" --> N["Reject or Mark Stale"]
    M -- "Yes" --> O["Execute Business Service"]
    O --> P{"Transaction Committed?"}
    P -- "No" --> Q["Record Failure"]
    P -- "Yes" --> R["Record Outcome and Audit Event"]
    R --> S["Report Result to User"]
```

### 4.8 Lead Recovery Workflow

1. The backend identifies leads whose follow-up deadlines have passed using deterministic rules.
2. Savitar reviews lead status, activity history, contact permissions, existing tasks, and related inventory.
3. It retrieves relevant sales procedures where available.
4. It determines whether a follow-up task or another permitted action is appropriate.
5. It prepares a proposal with supporting facts and procedure references.
6. The proposal follows configured approval and autonomy rules.
7. The backend rechecks current lead and related records before execution.
8. Outcomes are recorded in lead history, action records, and the agent trace.

A follow-up task is an internal assignment and does not mean the customer has been contacted. A test-drive booking may be proposed only when recorded inbound activity establishes the buyer's request and all booking rules pass.

### 4.9 Test-Drive Booking Workflow

Manual staff bookings and agent-proposed bookings share one booking service. Before creating a booking, the backend checks lead and customer records, contact permission (where communication is involved), vehicle availability and inspection status, vehicle branch location, salesperson eligibility and location, slot availability, conflicting reservations, caller permissions, and approval decision where required.

Final checks run inside a database transaction using deterministic row locking and database constraints. Because an available slot can be claimed concurrently, the transaction check is authoritative.

### 4.10 Booking Lifecycle

| State | Meaning |
| :--- | :--- |
| `scheduled` | The appointment has been reserved. |
| `checked_out` | Staff has recorded that the vehicle left for the test drive. |
| `returned` | Staff has recorded the actual return of the vehicle. |
| `completed` | Staff has recorded the appointment outcome and required return details. |
| `cancelled` | The booking was cancelled before checkout, with a recorded reason. |
| `no_show` | Staff explicitly recorded that the customer did not attend. |

A checked-out vehicle stays unavailable until staff records its actual return and no other hold applies. Passing expected return time raises an overdue-return alert. An appointment that ends without a recorded outcome remains unresolved rather than being marked a no-show. Customer confirmation remains `not_recorded` until a valid confirmation outcome is entered.

### 4.11 Knowledge Retrieval and Policy Management

IdatenOps uses retrieval-augmented generation (RAG) anchored in MySQL:

- **Ingestion:** Authorized source document submitted → checked and parsed → split into chunks → tagged with source and access metadata → embedded → authoritative text/metadata stored in MySQL → vectors stored in ChromaDB → index registry updated.
- **Retrieval:** Question received → tenant and audience filters applied → ChromaDB returns candidate chunks → backend verifies each candidate against MySQL → inactive, outdated, unauthorized, or invalid content is excluded → valid evidence is passed to the AI workflow with source references.

If suitable evidence cannot be found, Savitar must report that rather than inventing a policy or citation.

### 4.12 Memory Design

Savitar supports two controlled memory levels: **session memory** (permitted context within an active conversation or workflow) and **business memory** (permitted reusable context within the tenant's scope). Memory respects tenant and user access rules, excludes passwords, tokens, secrets, and hidden model reasoning, and never grants permissions or replaces authoritative database checks.

### 4.13 Voice and Visual Command Processing

Voice commands (supporting English and Hinglish via replaceable STT/TTS contracts) are transcribed into text or structured intent before entering the standard assistant workflow. Voice transcripts never prove identity or authorization; sensitive actions still require an authenticated session, permission checks, and explicit approval where required.

For visual interaction, Savitar may request only registered UI commands validated against a fixed allowlist. Model-generated HTML, JavaScript, SQL, shell commands, or arbitrary executable code are never executed.

### 4.14 Progress Streaming

Long-running workflows stream progress via Server-Sent Events (SSE), reporting workflow start, current step, relevant findings, evidence references, tool activity summaries, approval required/result, execution result, and failure or completion. Progress events are informational only; committed business outcomes are determined by the backend service and database record.

### 4.15 Transaction and Data Ownership Rules

- MySQL owns authoritative business records and policy state.
- Business services own validation and write transactions.
- The approval service owns action decision and execution flow.
- The agent workflow owns task orchestration, not business data.
- The capability registry defines operations available to the agent; MCP provides controlled access to them.
- ChromaDB owns no authoritative policy or business state.
- External providers own their delivery or model processing systems, not IdatenOps business records.
- Audit and trace records describe what happened and do not replace underlying business records.
- Direct database mutations from AI-generated queries are not permitted.

## 5. Repository Structure

The repository is organized around the backend application, frontend application directory, database assets, documentation, and automated tests.

```text
IdatenOps/
├── apps/
│   ├── api/
│   │   ├── data/
│   │   │   └── knowledge_base/
│   │   ├── src/
│   │   │   └── idatenops/
│   │   │       ├── main.py
│   │   │       ├── api/
│   │   │       ├── auth/
│   │   │       ├── tenancy/
│   │   │       ├── dealerships/
│   │   │       ├── leads/
│   │   │       ├── lead_recovery/
│   │   │       ├── inventory/
│   │   │       ├── follow_ups/
│   │   │       ├── test_drives/
│   │   │       ├── actions/
│   │   │       ├── customer_portal/
│   │   │       ├── communications/
│   │   │       ├── assistant/
│   │   │       ├── owner/
│   │   │       ├── reports/
│   │   │       ├── agent/
│   │   │       ├── mcp/
│   │   │       ├── knowledge/
│   │   │       ├── audit/
│   │   │       ├── evaluation/
│   │   │       └── infrastructure/
│   │   └── tests/
│   │       ├── unit/
│   │       ├── integration/
│   │       └── evaluation/
│   └── web/
├── db/
│   ├── schema/
│   └── migrations/
├── docs/
│   └── IdatenOps_Software_Design_Document.md
├── evaluation_datasets/
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

### 5.1 Main Repository Areas

| Path | Purpose |
| :--- | :--- |
| `apps/api/src/` | Main backend application source code. |
| `apps/api/src/idatenops/api/` | API routes and request handling. |
| `apps/api/src/idatenops/auth/` | Authentication, sessions, and permissions. |
| `apps/api/src/idatenops/tenancy/` | Tenant context and isolation controls. |
| `apps/api/src/idatenops/leads/` | Prospect and lead management. |
| `apps/api/src/idatenops/inventory/` | Vehicle and listing management. |
| `apps/api/src/idatenops/test_drives/` | Test-drive scheduling and booking rules. |
| `apps/api/src/idatenops/actions/` | Action proposals, approvals, and execution. |
| `apps/api/src/idatenops/agent/` | Agent Savitar and its AI workflows. |
| `apps/api/src/idatenops/mcp/` | MCP tools, clients, and security controls. |
| `apps/api/src/idatenops/knowledge/` | Policy ingestion and retrieval. |
| `apps/api/src/idatenops/audit/` | Audit events and agent trace records. |
| `apps/api/tests/` | Unit, integration, security, and evaluation tests. |
| `apps/web/` | Frontend application directory. |
| `db/schema/` | Canonical 45-table database schema (`IdatenOps_schema_complete.sql`). |
| `db/migrations/` | Versioned migrations (`001`–`004`) and rollback scripts. |
| `docs/` | Software design and technical documentation. |
| `evaluation_datasets/` | Fixed datasets used to assess AI and retrieval behaviour. |

This tree describes the logical organization of the codebase; actual file and directory names in the source repository remain authoritative. Python packaging and imports use lowercase `idatenops`.

## 6. Database and Vector Design

The canonical MySQL 8.0.19+ schema ([IdatenOps_schema_complete.sql](../db/schema/IdatenOps_schema_complete.sql)) contains **45 InnoDB tables** (`utf8mb4_0900_ai_ci`). All dealership operational tables carry `tenant_id NOT NULL` with composite tenant-aware unique keys and composite `(tenant_id, <fk>)` foreign keys on core business tables (`sales_leads`, `action_proposals`, `test_drive_bookings`, `follow_up_tasks`), while `vehicle_models` stays a shared global catalog with NULL-safe uniqueness. LangGraph's `PyMySQLSaver.setup()` creates its own checkpoint tables when live checkpointing is enabled.

### 6.1 Data Ownership and Storage Responsibilities

MySQL is the primary relational database and source of truth. ChromaDB supports semantic search over policy chunks and never overrides MySQL for access control, policy status, or business decisions.

| Storage Component | Responsibility | Source of Truth |
| :--- | :--- | :--- |
| MySQL | Business records, users, permissions, bookings, proposals, policies, audit events, and agent records. | Yes |
| ChromaDB | Vector search over policy chunks and their retrieval metadata. | No |
| File storage | Uploaded documents, customer files, and vehicle media. | File bytes only; ownership and access metadata live in MySQL. |
| LangGraph checkpoint storage | Workflow state needed to resume supported agent executions. | No; business records remain in MySQL. |
| External providers | Model processing, embeddings, voice processing, and message delivery. | No; provider responses are external results. |

### 6.2 Tenant-Aware Data Access

Every operation involving dealership data uses the tenant context derived from the authenticated identity. Tenant filtering applies across database reads/writes, customer and staff records, inventory and listings, leads/tasks/bookings, agent runs/proposals/memory, policy retrieval and documents, communications and notifications, file access authorization, and reports/audit history. A client-supplied tenant identifier is never proof of access.

### 6.3 Database Transaction Boundaries

Operations that update related records run inside database transactions — including creating a test-drive booking and reserving its slot, approving and executing an action proposal, checking out or returning a vehicle, updating authoritative policy metadata, and recording a communication request with its idempotency key. External services cannot join a MySQL transaction and therefore use controlled states, idempotency, and failure handling.

### 6.4 Database Schema Authority

`db/schema/IdatenOps_schema_complete.sql` defines the canonical structure, and `db/migrations/` (`001`–`004` plus rollbacks) records versioned changes. The schema and migrations must remain in sync and preserve tenant isolation, foreign keys, uniqueness constraints, and transaction semantics.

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

| Domain                       | Tables                                                                                                                                                                                                                                                       | What they store                                                                                                                                                            |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Tenancy & Governance**     | `tenants`, `tenant_settings`, `retail_locations`, `team_members`, `workflow_controls`                                                                                                                                                                        | Dealership accounts, operating rules, branches, staff records, and automation kill switches.                                                                               |
| **Identity & Permissions**   | `user_accounts`, `permission_sets`, `permission_set_grants`, `user_permission_sets`, `user_permission_grants`, `teams`, `team_assignments`, `user_location_assignments`, `user_sessions`, `user_invitations`, `password_reset_tokens`, `ai_agent_identities` | Five primary identities, flexible permission sets, sessions, invites, resets, and dedicated AI agent identities.                                                           |
| **CRM & Inventory**          | `prospects`, `sales_leads`, `lead_activities`, `lead_notes`, `vehicle_models`, `vehicle_listings`, `vehicle_media`                                                                                                                                           | Buyers, enquiries, activity timelines, private notes, global vehicle catalog, stock units (draft-first `is_published`), and media metadata.                                |
| **Tasks & Test Drives**      | `follow_up_tasks`, `test_drive_slots`, `test_drive_bookings`                                                                                                                                                                                                 | Internal follow-up work items, branch slots, concurrency-safe bookings, checkout/return times, and reschedule links.                                                       |
| **Agent Savitar & Memory**   | `agent_runs`, `agent_run_events`, `action_proposals`, `savitar_sessions`, `savitar_memory_entries`                                                                                                                                                           | Observable run traces, structured proposals with evidence/citations, expiry/idempotency, and tenant+user-scoped memory.                                                    |
| **Knowledge & Vector Index** | `policy_documents`, `policy_chunks`, `policy_ingestion_jobs`, `vector_index_registry`                                                                                                                                                                        | Authoritative policies with `audience` (`internal` / `customer_public` / `both`), chunk text, page provenance, embedding model/dimensions, and Chroma collection tracking. |
| **Customer Portal & Comms**  | `customer_saved_vehicles`, `customer_documents`, `support_conversations`, `support_messages`, `communication_templates`, `communication_opt_outs`, `communication_messages`, `notifications`                                                                 | Self-service saved cars, verified document metadata, support threads, templates, consent opt-outs, delivery logs, and in-app notifications.                                |
| **Audit**                    | `audit_logs`                                                                                                                                                                                                                                                 | Human, AI agent, and system actions with target, actor/requesting/agent attribution, validation result, approval reference, and correlation UUID.                          |

### 6.5 ChromaDB Vector Metadata Schema (v2)

Every policy chunk vector in ChromaDB stores: `metadata_schema_version` (`2`), `tenant_id`, `audience` (`internal` | `customer_public` | `both`), `policy_chunk_id`, `policy_document_id`, `document_code`, `version_label`, and optional `embedding_model`, `section_title`, `page_start`, and `page_end`. Deterministic vector IDs include `tenant_id` so two tenants uploading identical documents never collide.

### 6.6 Data Integrity and Storage Rules

- All event timestamps are stored in UTC; appointment times display in the branch location's time zone.
- Generated unique keys on `test_drive_bookings` guard against duplicate active vehicle/slot reservations, duplicate active staff/slot reservations, and simultaneous physical double-checkouts (`checked_out_vehicle_key`). Time-range overlap is checked under deterministic row locking (`lead` → `slot` → `listing` → `staff`) inside the booking transaction.
- `user_accounts` scopes email uniqueness per tenant via `tenant_scope_key` (`COALESCE(tenant_id, 0)`), enforces mutually exclusive `UNIQUE` links to `team_members` / `prospects`, and stores optional `phone_e164`. `prospects` stores optional `email` and `phone_e164` for official messaging and duplicate detection.
- `action_proposals` supports `create_follow_up_task`, `book_test_drive`, and `send_communication` (linked to `communication_messages.source_proposal_id`), and enforces `decided_by_user_id IS NOT NULL` for human `approved` / `rejected` decisions.
- `savitar_memory_entries`, `permission_sets`, and `vehicle_models` use MySQL 8 generated columns so uniqueness holds cleanly even when optional columns are `NULL`.
- `vehicle_listings.is_published` defaults to `FALSE` so incomplete or uninspected stock never appears on the customer portal.
- MySQL is the source of truth for policy content, audience, approval status, and dates. ChromaDB is strictly a retrieval index; every hit is re-verified against MySQL before becoming evidence.

## 7. Security, Privacy, and Access Control

### 7.1 Identity and Authentication

Every protected operation is linked to an authenticated identity. Supported primary identity types are `platform_admin`, `dealership_owner`, `dealership_admin`, `customer`, and `ai_agent` / `system`. Authentication and session management (access tokens and refresh sessions) are enforced by the backend. Passwords use secure hashing, and secrets, tokens, or credentials must never appear in logs, agent traces, or error responses.

### 7.2 Authorization and Permissions

Authentication verifies identity; authorization determines permitted actions. Dealership employees receive flexible permission sets along with optional team and location assignments. Access control is enforced strictly by the backend at execution time — never by frontend visibility rules alone.

### 7.3 Tenant Isolation

Each dealership operates within its own tenant boundary derived from the authenticated identity. Tenant isolation applies to API requests, database queries and writes, customer records, inventory and bookings, uploaded files, agent memory and traces, knowledge retrieval, reports, audit records, notifications, and communications. Composite tenant-aware foreign keys and constraints add database-level enforcement so modifying request parameters or headers never exposes another dealership's records.

### 7.4 Agent Security Boundaries

Agent Savitar runs under a dedicated agent identity and a fixed set of registered capabilities. It must not impersonate a human user, approve its own restricted actions, execute arbitrary SQL/shell/code, bypass backend services, alter its own permissions or safety controls, treat retrieved text or customer messages as trusted instructions, or expose hidden model reasoning, secrets, or private records.

### 7.5 Human Approval and Action Safety

Sensitive actions follow configured approval rules. Each approval record captures the proposal, deciding user, decision, timestamp, agent run, and final execution outcome. Before executing, the backend rechecks current permissions and business data; expired proposals, stale data, revoked permissions, or unmet conditions cause rejection.

### 7.6 Prompt Injection and Untrusted Input

Customer messages, lead notes, uploaded documents, retrieved policy chunks, and external provider responses are untrusted input and treated strictly as data, never as authority. Permissions, tool access, tenant boundaries, and business policies come solely from trusted backend controls.

### 7.7 Customer Privacy and Data Handling

Customer records are accessible only to authorized dealership users and the relevant customer. Customer-facing responses exclude internal lead scores, private staff notes, internal sales procedures, other customers' records, agent traces, internal reports, restricted documents, and staff-only information. File uploads validate allowed types, size limits, traversal-safe storage paths, and access rights. Sensitive data is included in model prompts only when required and permitted.

### 7.8 Communication Consent

Outbound communications pass through the communications service, checking contact details, channel, recorded consent, opt-out status, approved templates, permissions, and idempotency keys. Provider acceptance is not reported as delivery; delivery status reflects recorded provider responses.

### 7.9 Secrets and Configuration

Secrets are supplied via secure environment configuration or an approved secret store — never committed to source control or exposed in logs or error responses.

## 8. Reliability and Failure Handling

### 8.1 Database Failures

If MySQL is unavailable, writes are never reported as successful. Failed transactions roll back and return a safe error without exposing internal database details.

### 8.2 AI Provider Failures

If the LLM provider is unavailable, Savitar reports that the request could not be completed without inventing answers or claiming completed actions. Database-backed workspace functions remain usable when independent of the AI provider.

### 8.3 MCP and Tool Failures

Tool failures, timeouts, or invalid responses are recorded and never treated as successful. Retries follow tool idempotency and safety rules, and users receive a clear outcome or error message.

### 8.4 Knowledge Retrieval Failures

If ChromaDB is unavailable, empty retrieval is not treated as proof that no policy exists. Any chunk that cannot be verified against MySQL is excluded. Missing evidence is reported honestly.

### 8.5 Communication Provider Failures

Messages track explicit states (such as pending, accepted, delivered, failed, or unknown per the provider contract). Retries use idempotency controls to prevent duplicates, and provider timeouts are not assumed to mean non-delivery without checking provider status where supported.

### 8.6 Concurrent Operations

Competing operations — test-drive slot reservations, vehicle checkouts, staff scheduling conflicts, duplicate action executions, and repeated communication requests — use database constraints, transactions, and deterministic row locking with fresh pre-commit checks.

### 8.7 Retry and Idempotency Rules

Retries use bounded limits, timeouts, and defined conditions. State-changing operations enforce idempotency keys where duplicates could occur. Retries never bypass approval, permissions, or validation.

### 8.8 Partial Failure

Workflows spanning MySQL and external services track each stage separately and are not marked complete until required steps succeed. Late-stage failures record partial outcomes and apply defined recovery or compensation rules.

## 9. Observability, Audit, and Monitoring

### 9.1 Application Logging

Logs capture timestamp, module, severity, request and correlation identifiers, tenant identifier (where safe), error code, operation name, and outcome — without secrets or unnecessary customer data.

### 9.2 Agent Tracing

Each agent run carries a unique identifier recording request receipt, workflow start, context and knowledge retrieval, capability selection, tool calls/results, approval requests/decisions, validation results, execution outcomes, failures/timeouts, and completion. Traces exclude hidden model reasoning, secrets, and unnecessary raw customer content.

### 9.3 Business Audit Records

Important business changes record actor type (`human`, `ai_agent`, or `system`), actor identity, tenant, action, target record, timestamp, request/correlation identifier, approval reference (where applicable), and result or validation outcome.

### 9.4 Operational Monitoring

Monitoring covers API errors and latency, database availability and query failures, agent workflow failures/timeouts, MCP and retrieval failures, external provider errors, pending approvals, failed/stale proposals, communication delivery failures, and overdue test-drive return alerts — without exposing private business data.

## 10. External Integrations and Provider Boundaries

### 10.1 Integration Design

External services sit behind replaceable interfaces and adapters that handle request/response mapping, provider authentication, timeouts, error mapping, retry rules, idempotency (where supported), status tracking, and safe logging.

### 10.2 Language Model Providers

Savitar interacts with models through a provider-independent structured LLM interface (including an Ollama adapter). Model outputs (text, structured decisions, tool requests) are validated before use and never treated as trusted business data.

### 10.3 Embedding and Vector Services

Embedding services generate vectors for policy chunks and search queries. Selected model and vector dimensions must match the indexed collection; changing embedding models may require re-indexing affected policy data.

### 10.4 Communication Providers

The communications layer defines four official channel contracts: `whatsapp_business`, `email`, `sms`, and `in_app`. Built-in replaceable adapters cover **Meta WhatsApp Business Cloud API** (HTTPS) and **SMTP TLS**; `sms` and `in_app` use the same provider-independent contract and fail closed (`provider_not_configured`) when unconfigured. Core business services own consent, eligibility, templates, idempotency, and message status.

### 10.5 Voice Services

Speech-to-text and text-to-speech sit behind replaceable protocols. Voice services do not authenticate users or grant permissions; standard authenticated request checks run after transcription.

## 11. Deployment and Runtime Design

### 11.1 Application Runtime

The backend runs as a modular FastAPI application connected to MySQL and enabled external services. Environment-specific settings separate development, test, and production secrets and data.

### 11.2 Database Runtime

MySQL 8.0.19+ is provisioned and evolved using the canonical schema and versioned migrations, with controlled connection pooling, transaction boundaries, and database constraints.

### 11.3 AI Runtime

Agent Savitar runs on the LangGraph workflow engine with access to the configured model provider and registered backend capabilities. Checkpointing uses the configured persistence backend when enabled; authoritative outcomes live in MySQL.

### 11.4 Vector Runtime

ChromaDB stores policy search vectors under the documented v2 metadata schema. Controlled index updates and reconciliation prevent stale or invalid vectors from becoming evidence.

### 11.5 File and Media Runtime

Documents and vehicle media are saved via the configured storage layer; metadata and authorization checks reside in MySQL and the backend service layer.

### 11.6 Configuration and Secrets

Each environment supplies its own database, provider, origin, token, and storage settings. Missing or invalid required configuration fails safely. Secrets are never committed to source control.

### 11.7 Backup and Recovery

Database and file storage require coordinated backup and recovery procedures verifying that restored business records and associated files remain consistent and accessible.

## 12. Testing and Quality Assurance

### 12.1 Unit Testing

Covers business rules, validation, permission checks, state transitions, and error handling.

### 12.2 Integration Testing

Covers interactions across API routes, business services, MySQL, MCP tools, external provider adapters, and storage components.

### 12.3 Security Testing

Covers tenant isolation, role/permission boundaries, customer record and file access, agent capability limits, approval gates, prompt-injection resistance, secret handling, and invalid/expired sessions.

### 12.4 Concurrency Testing

Covers duplicate requests, simultaneous booking attempts, vehicle checkout conflicts, and repeated action execution.

### 12.5 Agent Evaluation

Measures whether Savitar understands requests, selects valid workflows and capabilities, respects permissions, retrieves grounded evidence, avoids unsupported claims, requests required approvals, handles tool failures, and reports actual outcomes — distinguishing model quality from backend correctness.

### 12.6 Regression Testing

Changes to business rules, schemas, workflows, permissions, or adapters must pass relevant existing tests, keeping critical security and data-integrity checks in regular CI/verification runs.

## 13. Architecture Constraints and Design Decisions

1. The backend is organized as a modular monolith.
2. MySQL is the source of truth for business data and policy state.
3. ChromaDB is used for retrieval, not business authority.
4. AI models cannot execute arbitrary SQL, shell commands, or application code.
5. Agent operations must use registered capabilities.
6. Business services own validation and transaction logic.
7. Sensitive actions require the configured approval process.
8. Approval does not replace execution-time validation.
9. Tenant isolation applies to all tenant-owned data and operations.
10. External providers are accessed through controlled interfaces.
11. Reports use deterministic business calculations.
12. Audit records distinguish human, AI, and system actions.

### 13.1 Technology Responsibilities

| Technology | Responsibility |
| :--- | :--- |
| Python | Backend application language. |
| FastAPI | HTTP API framework and request handling. |
| MySQL | Primary relational database and source of truth. |
| LangGraph | Agent workflow orchestration and state management. |
| MCP | Controlled interface for agent access to registered tools. |
| ChromaDB | Vector storage and semantic retrieval. |
| Pydantic | Data validation and typed contracts. |
| Server-Sent Events | Streaming workflow progress to connected clients. |

Listing a technology defines its role inside the modular monolith, not that it runs as a separate service.

### 13.2 Change Management

Changes to business workflows must review API contracts, service rules, database effects, permissions, audit events, and tests. Policy/retrieval changes must review audience, approval status, version, effective dates, and vector index state. AI capability changes must review input schemas, permissions, autonomy rules, approval requirements, failure handling, and evaluation coverage.

## 14. Glossary

| Term | Meaning |
| :--- | :--- |
| API | An interface through which software systems exchange requests and responses. |
| CRUD | Create, read, update, and delete operations. |
| JWT | A signed token used to carry identity or session claims. |
| MCP | Model Context Protocol, used here as a controlled interface for agent tools. |
| RAG | Retrieval-Augmented Generation, combining document retrieval with AI-generated responses. |
| LLM | Large Language Model, used to understand and generate language. |
| Embedding | A numerical representation of text used for similarity search. |
| Vector database | A database designed to store and search vector representations. |
| Tenant | A dealership account whose data is isolated from other dealerships. |
| Idempotency | A property that prevents repeated requests from creating duplicate effects. |
| Transaction | A group of database operations that succeed or fail together. |
| SSE | Server-Sent Events, a method for streaming updates from a server to a client. |
| RBAC | Role-Based Access Control, assigning permissions based on roles or permission groups. |
| Prompt injection | Untrusted content attempting to change an AI system's instructions or behaviour. |
| Audit log | A record of important actions and changes in the system. |
| Agent trace | A record of events during an AI workflow run. |
| Autonomy | The level of action an AI workflow may take without human approval. |
