import { describe, expect, it, vi, beforeEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, act } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { VehicleInventoryPage } from "@/features/inventory/VehicleInventoryPage";
import { PolicyKnowledgeBasePage } from "@/features/policies/PolicyKnowledgeBasePage";
import { inventoryApi } from "@/lib/api/endpoints/inventoryApi";
import { commsAndPoliciesApi } from "@/lib/api/endpoints/commsAndPoliciesApi";
import { useAuthSessionStore } from "@/stores/authSessionStore";

function renderWithProviders(ui: React.ReactElement, initialEntry = "/") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialEntry]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Batch D workflows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useAuthSessionStore.getState().setActor({
      user_id: 10,
      tenant_id: 1,
      identity_type: "dealership_owner",
      email: "owner@example.in",
      display_name: "Meera Nair",
      permissions: [
        "inventory.read",
        "inventory.write",
        "policies.read",
        "policies.manage",
      ],
      team_ids: [],
      location_ids: [1],
      linked_prospect_id: null,
      linked_team_member_id: 2,
      acting_agent_code: null,
      requesting_user_id: null,
    });
  });

  it("blocks direct sale/withdraw buttons when a vehicle is checked out", async () => {
    vi.spyOn(inventoryApi, "listListings").mockResolvedValue({
      items: [
        {
          listing_id: 15,
          tenant_id: 1,
          stock_number: "STK-015",
          location_id: 1,
          vehicle_model_id: 4,
          make: "Honda",
          model_name: "City",
          variant: "ZX",
          fuel_type: "petrol",
          transmission: "automatic",
          body_type: "sedan",
          registration_year: 2024,
          odometer_km: 12000,
          asking_price: 1350000,
          condition_grade: "excellent",
          inspection_status: "passed",
          listing_status: "checked_out",
          is_published: true,
          public_summary: null,
          acquired_at: null,
          listed_at: null,
          sold_at_utc: null,
          age_days: 12,
        },
      ],
      total: 1,
      page: 1,
      page_size: 25,
    });
    vi.spyOn(inventoryApi, "findAlternatives").mockResolvedValue([]);

    const view = renderWithProviders(
      <VehicleInventoryPage />,
      "/workspace/inventory?selected=15",
    );

    expect(
      await view.findByText(/currently out on a test drive/i),
    ).toBeInTheDocument();
    expect(view.queryByRole("button", { name: /Mark Sold/i })).not.toBeInTheDocument();
  });

  it("requires confirmation before approving a draft policy", async () => {
    vi.spyOn(commsAndPoliciesApi, "listPolicyVersions").mockResolvedValue([
      {
        policy_document_id: 9,
        document_code: "TD-POL",
        title: "Test Drive Safety Policy",
        version_label: "v2",
        status: "draft",
        audience: "both",
        content_sha256: null,
        effective_from: null,
        effective_to: null,
        chunk_count: 4,
        is_effective_today: false,
      },
    ]);
    vi.spyOn(commsAndPoliciesApi, "listFailedIngestions").mockResolvedValue([]);
    const updateSpy = vi
      .spyOn(commsAndPoliciesApi, "updatePolicyStatus")
      .mockResolvedValue({
        policy_document_id: 9,
        document_code: "TD-POL",
        title: "Test Drive Safety Policy",
        version_label: "v2",
        status: "approved",
        audience: "both",
        content_sha256: null,
        effective_from: null,
        effective_to: null,
        chunk_count: 4,
        is_effective_today: true,
      });

    const view = renderWithProviders(<PolicyKnowledgeBasePage />);
    await view.findByText("Test Drive Safety Policy");

    await act(async () => {
      view.getByRole("button", { name: "Approve" }).click();
    });
    expect(updateSpy).not.toHaveBeenCalled();

    await act(async () => {
      view.getByRole("button", { name: "Confirm status change" }).click();
    });
    await vi.waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(9, "approved");
    });
  });
});
