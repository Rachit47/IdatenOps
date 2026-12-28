import { beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { LandingPage } from "@/features/landing/LandingPage";
import { SavitarFloatingHud } from "@/components/savitar/SavitarFloatingHud";
import { assistantApi } from "@/lib/api/endpoints/assistantApi";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useSavitarStore } from "@/stores/savitarStore";

function renderApp(ui: React.ReactElement, initialEntries = ["/"]) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("LandingPage and Adaptive 3-Form Savitar HUD", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useAuthSessionStore.getState().clearSession();
    useSavitarStore.getState().resetInteraction();
    useSavitarStore.getState().setHudOpen(false);
    useSavitarStore.getState().setTranscriptDraft("");
  });

  it("renders SEO landing page with Squadron Supreme Motors, Rachit, and natural copy", () => {
    const view = renderApp(<LandingPage />);
    expect(view.getByRole("heading", { level: 1 })).toHaveTextContent(
      /Run your used-car showroom/i,
    );
    expect(view.getByText("Squadron Supreme Motors")).toBeInTheDocument();
    expect(view.getAllByText(/Rachit/i).length).toBeGreaterThan(0);
    expect(view.container.textContent).not.toMatch(/Apex Motors|Anjali Verma|clarity without chaos|seamless orchestration/i);

    // Interactive 3-step loop switches cleanly
    fireEvent.click(view.getByRole("button", { name: /You review/i }));
    expect(view.getByText(/Paused in Amber until your team approves/i)).toBeInTheDocument();
    fireEvent.click(view.getByRole("button", { name: /Cleanly booked/i }));
    expect(view.getAllByText(/TD-0731/i).length).toBeGreaterThan(0);

    // Dual-audience sliding pill switcher
    fireEvent.click(view.getByRole("button", { name: "For Car Buyers" }));
    expect(view.getByText("Inspected cars only")).toBeInTheDocument();

    // Spotlight chip interaction
    fireEvent.click(view.getByRole("button", { name: "Test safety block" }));
    expect(view.getByText(/Blocked an unapproved request/i)).toBeInTheDocument();
  });

  it("morphs Savitar across Form A (Standby), Form B (Stage), and Form C (Acoustic Ribbon)", async () => {
    useAuthSessionStore.getState().setActor({
      user_id: 1,
      tenant_id: 1,
      identity_type: "dealership_owner",
      email: "owner@squadron.test",
      display_name: "Owner",
      permissions: ["ai.invoke", "leads.read"],
      team_ids: [],
      location_ids: [],
      linked_prospect_id: null,
      linked_team_member_id: null,
      acting_agent_code: null,
      requesting_user_id: null,
    });

    vi.spyOn(assistantApi, "sendVoiceCommand").mockResolvedValue({
      state: "acting",
      effective_transcript: "Show SUV leads without a test drive",
      recognized_intent: "search_leads",
      spoken_response_text: "Opening overdue SUV leads.",
      structured_command: {
        command: "SEARCH_LEADS",
        query_text: "SUV",
        requires_human_confirmation: false,
      },
      evidence_references: [],
      approval_required: false,
      workflow_status: "completed",
      blocked_reason: null,
    });

    const view = renderApp(<SavitarFloatingHud mode="workspace" />, ["/workspace/leads"]);

    // Form A: Standby Pill
    expect(view.getByText("Speak or press Ctrl+K")).toBeInTheDocument();

    // Open Form B via Ctrl+K
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    await waitFor(() => {
      expect(view.getByRole("region", { name: /command stage/i })).toBeInTheDocument();
    });

    // Execute allowlisted UI command -> auto-morphs into Form C Acoustic Ribbon
    fireEvent.click(view.getByRole("button", { name: "Show SUV leads without a test drive" }));
    await waitFor(() => {
      expect(view.getByRole("region", { name: /active ribbon/i })).toBeInTheDocument();
    });

    // Expand back to Form B
    fireEvent.click(view.getByRole("button", { name: "Expand Savitar" }));
    await waitFor(() => {
      expect(view.getByRole("region", { name: /command stage/i })).toBeInTheDocument();
    });
  });
});
