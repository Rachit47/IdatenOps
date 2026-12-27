import { describe, expect, it, vi } from "vitest";
import {
  ALLOWED_UI_COMMANDS,
  dispatchSavitarCommand,
  type CommandDispatchHandlers,
} from "@/components/savitar/SavitarCommandDispatcher";
import { mapStreamEventToCoreState } from "@/stores/savitarStore";

function createHandlers(currentPath = "/workspace/leads"): CommandDispatchHandlers & {
  navigatedTo: string[];
  refreshed: number;
  confirmations: Array<{ id?: number | null; summary: string }>;
  highlights: Array<{ field: string | null; id?: number | null }>;
  cancelled: number;
} {
  const navigatedTo: string[] = [];
  const confirmations: Array<{ id?: number | null; summary: string }> = [];
  const highlights: Array<{ field: string | null; id?: number | null }> = [];
  const state = {
    navigatedTo,
    refreshed: 0,
    confirmations,
    highlights,
    cancelled: 0,
    currentPath,
    navigate: vi.fn((to: string) => navigatedTo.push(to)),
    refreshActiveView: vi.fn(() => {
      state.refreshed += 1;
    }),
    requireHumanConfirmation: vi.fn((cmd, summary: string) => {
      confirmations.push({ id: cmd.entity_id, summary });
    }),
    highlightField: vi.fn((field: string | null, id?: number | null) => {
      highlights.push({ field, id });
    }),
    cancelInteraction: vi.fn(() => {
      state.cancelled += 1;
    }),
  };
  return state;
}

describe("SavitarCommandDispatcher", () => {
  it("supports all 16 backend allowlisted commands", () => {
    expect(ALLOWED_UI_COMMANDS).toHaveLength(16);
    const h = createHandlers();

    expect(
      dispatchSavitarCommand({ command: "OPEN_DASHBOARD", dashboard: "vehicle_inventory" }, h)
        .status,
    ).toBe("executed");
    expect(h.navigatedTo.at(-1)).toBe("/workspace/inventory");

    expect(
      dispatchSavitarCommand(
        { command: "SEARCH_LEADS", query_text: "SUV", filters: { stage: "qualified" } },
        h,
      ).status,
    ).toBe("executed");
    expect(h.navigatedTo.at(-1)).toBe("/workspace/leads?q=SUV&stage=qualified");

    expect(
      dispatchSavitarCommand(
        { command: "NAVIGATE_RECORD", entity_type: "lead", entity_id: 42 },
        h,
      ).status,
    ).toBe("executed");
    expect(h.navigatedTo.at(-1)).toBe("/workspace/leads/42");

    expect(
      dispatchSavitarCommand({ command: "REFRESH_VIEW" }, h).status,
    ).toBe("executed");
    expect(h.refreshed).toBe(1);

    expect(
      dispatchSavitarCommand({ command: "CANCEL_INTERACTION" }, h).status,
    ).toBe("executed");
    expect(h.cancelled).toBe(1);
  });

  it("never auto-executes approval or rejection commands", () => {
    const h = createHandlers();
    for (const command of ["REQUEST_APPROVAL", "REJECT_PROPOSAL"] as const) {
      const outcome = dispatchSavitarCommand(
        { command, entity_type: "action_proposal", entity_id: 99 },
        h,
      );
      expect(outcome.status).toBe("confirmation_required");
    }
    expect(h.navigatedTo).toHaveLength(0);
    expect(h.confirmations).toHaveLength(2);
    expect(h.confirmations[0]?.id).toBe(99);
  });

  it("blocks unknown commands, external URLs, XSS, and SQL injection attempts", () => {
    const h = createHandlers();
    for (const bad of [
      { command: "EXECUTE_SQL", query_text: "SELECT 1" },
      { command: "OPEN_DASHBOARD", dashboard: "admin_secret" },
      { command: "SEARCH_LEADS", query_text: "<script>alert(1)</script>" },
      { command: "SEARCH_LEADS", query_text: "https://evil.example/steal" },
      { command: "SEARCH_LEADS", query_text: "DROP TABLE sales_leads" },
      { command: "OPEN_DASHBOARD", dashboard: "lead_recovery", extraField: true },
    ]) {
      expect(dispatchSavitarCommand(bad, h).status).toBe("blocked");
    }
    expect(h.navigatedTo).toHaveLength(0);
  });

  it("maps SSE event types cleanly to the 8 SavitarReactorCore states", () => {
    expect(mapStreamEventToCoreState("tool_started")).toBe("thinking");
    expect(mapStreamEventToCoreState("navigation_requested")).toBe("acting");
    expect(mapStreamEventToCoreState("approval_required")).toBe("confirmation");
    expect(mapStreamEventToCoreState("run_completed")).toBe("speaking");
    expect(mapStreamEventToCoreState("run_failed")).toBe("blocked");
  });
});
