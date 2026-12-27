import { describe, expect, it, vi, beforeEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, act } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { LeadReviewPage } from "@/features/lead-review/LeadReviewPage";
import { AgentActivityPage } from "@/features/agent-activity/AgentActivityPage";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { crmApi } from "@/lib/api/endpoints/crmApi";
import { tasksApi } from "@/lib/api/endpoints/tasksApi";
import { proposalsAndAuditApi } from "@/lib/api/endpoints/proposalsAndAuditApi";

function renderWithQuery(ui: React.ReactElement, initialEntry = "/") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialEntry]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Batch C workflows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useAuthSessionStore.getState().setActor({
      user_id: 10,
      tenant_id: 1,
      identity_type: "dealership_owner",
      email: "owner@example.in",
      display_name: "Meera Nair",
      permissions: ["leads.read", "leads.write", "leads.assign", "tasks.read", "tasks.write", "proposals.approve", "audit.read"],
      team_ids: [],
      location_ids: [1],
      linked_prospect_id: null,
      linked_team_member_id: 2,
      acting_agent_code: null,
      requesting_user_id: null,
    });
  });

  it("opens explicit human confirmation before approving a proposal", async () => {
    vi.spyOn(crmApi, "getLead").mockResolvedValue({
      lead_id: 7,
      tenant_id: 1,
      lead_code: "LD-0007",
      prospect_id: 3,
      location_id: 1,
      assigned_team_member_id: 2,
      primary_listing_id: null,
      lead_source: "website",
      stage: "qualified",
      requested_budget_min: 1200000,
      requested_budget_max: 1600000,
      requested_make: "Hyundai",
      requested_model: "Creta",
      requested_body_type: "suv",
      requested_fuel_type: "petrol",
      requested_transmission: "automatic",
      purchase_timeframe: "within_30_days",
      next_follow_up_at_utc: "2026-12-27T10:00:00Z",
      last_contact_at_utc: null,
      closed_at_utc: null,
      closed_reason: null,
      created_at_utc: "2026-12-20T09:00:00Z",
    });
    vi.spyOn(tasksApi, "listTasks").mockResolvedValue([]);
    vi.spyOn(crmApi, "listNotes").mockResolvedValue([]);
    const approveSpy = vi.spyOn(proposalsAndAuditApi, "approveProposal").mockResolvedValue({
      proposal_id: 42,
      proposal_status: "approved",
      action_type: "create_follow_up_task",
      decided_by: "owner@example.in",
      business_record_type: "follow_up_task",
      business_record_id: 99,
      reason_code: null,
      replayed: false,
    });

    const view = renderWithQuery(
      <Routes>
        <Route path="/workspace/leads/:leadId" element={<LeadReviewPage />} />
      </Routes>,
      "/workspace/leads/7?proposal=42",
    );

    await view.findByText("LD-0007");
    await act(async () => {
      view.getByRole("button", { name: "Approve" }).click();
    });

    // Must pause at confirmation dialog before calling approve API
    expect(approveSpy).not.toHaveBeenCalled();
    expect(await view.findByText("Approve proposal #42?")).toBeInTheDocument();

    await act(async () => {
      view.getByRole("button", { name: "Confirm approval" }).click();
    });
    await vi.waitFor(() => {
      expect(approveSpy).toHaveBeenCalledWith(42, "");
    });
  });

  it("renders audit events with plain-English actor attribution and state diffs", async () => {
    vi.spyOn(proposalsAndAuditApi, "listAuditEvents").mockResolvedValue([
      {
        audit_log_id: 1,
        tenant_id: 1,
        actor_type: "ai_agent",
        actor_label: "Savitar",
        actor_id: "savitar_v1",
        requesting_user_id: "10",
        acting_agent_id: "savitar_v1",
        action_name: "proposal_created",
        capability_name: "create_follow_up_task",
        target_type: "lead",
        target_id: 7,
        action_outcome: "success",
        validation_result: "passed",
        approval_ref: null,
        before_state: { stage: "new" },
        after_state: { stage: "qualified" },
        correlation_uuid: "abc-123",
        created_at_utc: "2026-12-27T11:30:00Z",
      },
    ]);

    const view = renderWithQuery(<AgentActivityPage />);
    expect(await view.findByText("Savitar")).toBeInTheDocument();
    const badges = view.getAllByText("AI Agent");
    expect(badges.some((el) => el.classList.contains("status-badge"))).toBe(true);
    expect(view.getByText("Proposal created")).toBeInTheDocument();
    expect(view.getByText("View before / after changes")).toBeInTheDocument();
  });
});
