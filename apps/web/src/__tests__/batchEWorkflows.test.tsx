import { describe, expect, it, vi, beforeEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, act } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { OwnerCommandCentrePage } from "@/features/owner-command/OwnerCommandCentrePage";
import { TeamAndAgentsPage } from "@/features/team-governance/TeamAndAgentsPage";
import { ownerAndGovernanceApi } from "@/lib/api/endpoints/ownerAndGovernanceApi";
import { useAuthSessionStore } from "@/stores/authSessionStore";

function renderWithProviders(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Batch E workflows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useAuthSessionStore.getState().setActor({
      user_id: 10,
      tenant_id: 1,
      identity_type: "dealership_owner",
      email: "owner@example.in",
      display_name: "Meera Nair",
      permissions: [
        "owner.dashboard",
        "ai.govern",
        "locations.read",
        "users.manage",
      ],
      team_ids: [],
      location_ids: [1],
      linked_prospect_id: null,
      linked_team_member_id: 2,
      acting_agent_code: null,
      requesting_user_id: null,
    });
  });

  it("does not request global platform metrics for a dealership owner", async () => {
    const metricsSpy = vi.spyOn(ownerAndGovernanceApi, "getPlatformMetrics");
    vi.spyOn(ownerAndGovernanceApi, "getOwnerDashboard").mockResolvedValue({
      tenant_id: 1,
      reports: {
        tenant_id: 1,
        total_leads: 20,
        new_leads: 5,
        overdue_leads: 3,
        won_leads: 4,
        lead_conversion_rate: 0.2,
        avg_lead_response_minutes: 18,
        total_tasks: 12,
        completed_tasks: 9,
        follow_up_completion_rate: 0.75,
        test_drives_booked: 8,
        test_drives_completed: 6,
        test_drive_completion_rate: 0.75,
        staff_performance: [],
        inventory_ageing: {
          days_0_to_30: 5,
          days_31_to_60: 2,
          days_61_to_90: 1,
          days_over_90: 0,
        },
        stock_available: 8,
        stock_reserved: 1,
        stock_sold: 3,
        stock_withdrawn: 0,
        vehicle_turnover_rate: 0.25,
        pending_proposals: 2,
      },
      alerts: [],
      failed_workflows_count: 0,
      ai_runs_count: 4,
      automation_controls: [],
      telemetry: {},
    });
    vi.spyOn(ownerAndGovernanceApi, "listWorkflowControls").mockResolvedValue([
      {
        workflow_code: "lead_follow_up",
        title: "Lead Follow-up Drafts",
        autonomy_level: 2,
        control_state: "active",
        non_overridable_restricted: false,
        reason_note: null,
      },
    ]);

    const view = renderWithProviders(<OwnerCommandCentrePage />);
    expect(await view.findByText("Lead Follow-up Drafts")).toBeInTheDocument();
    expect(metricsSpy).not.toHaveBeenCalled();
    expect(view.queryByText(/Platform Runtime Telemetry/i)).not.toBeInTheDocument();
  });

  it("handles null invitation_token gracefully in production", async () => {
    vi.spyOn(ownerAndGovernanceApi, "getDealershipProfile").mockResolvedValue({
      tenant_id: 1,
      tenant_code: "IDATEN-BLR",
      display_name: "Idaten Motors Bengaluru",
      legal_name: null,
      primary_city: "Bengaluru",
      primary_state: "Karnataka",
      timezone: "Asia/Kolkata",
      plan_tier: "standard",
      tenant_status: "active",
    });
    vi.spyOn(ownerAndGovernanceApi, "listLocations").mockResolvedValue([]);
    vi.spyOn(ownerAndGovernanceApi, "listTeams").mockResolvedValue([]);
    vi.spyOn(ownerAndGovernanceApi, "createInvitation").mockResolvedValue({
      invitation_id: 55,
      invitation_token: null,
      delivery_status: "out_of_band_required",
    });

    const view = renderWithProviders(<TeamAndAgentsPage />);
    await view.findByText("Send Invitation");

    const emailInput = view.getByLabelText("Email address");
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(
        window.HTMLInputElement.prototype,
        "value",
      )?.set;
      setter?.call(emailInput, "newstaff@example.in");
      emailInput.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => {
      view.getByRole("button", { name: "Create invitation" }).click();
    });

    expect(
      await view.findByText(/withheld in production/i),
    ).toBeInTheDocument();
  });
});
