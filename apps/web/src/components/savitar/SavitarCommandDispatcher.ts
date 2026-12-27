import { z } from "zod";
import type { StructuredUICommand, UICommandName } from "@/types/savitar";

export const ALLOWED_UI_COMMANDS = [
  "OPEN_DASHBOARD",
  "NAVIGATE_RECORD",
  "SEARCH_LEADS",
  "SEARCH_INVENTORY",
  "APPLY_FILTER",
  "SELECT_RECORD",
  "HIGHLIGHT_FIELD",
  "OPEN_TIMELINE",
  "SHOW_EVIDENCE",
  "SHOW_RECOMMENDATION",
  "SHOW_PROPOSAL",
  "REQUEST_APPROVAL",
  "REJECT_PROPOSAL",
  "CANCEL_INTERACTION",
  "REFRESH_VIEW",
  "GET_BUSINESS_INSIGHTS",
] as const satisfies readonly UICommandName[];

export const ALLOWED_DASHBOARD_ROUTES: Record<string, string> = {
  lead_recovery: "/workspace/leads",
  lead_review: "/workspace/leads",
  agent_trace: "/workspace/activity",
  agent_activity: "/workspace/activity",
  vehicle_inventory: "/workspace/inventory",
  test_drive_schedule: "/workspace/test-drives",
  owner_command_centre: "/workspace/owner",
  reports: "/workspace/owner",
};

const ENTITY_ROUTE_PREFIX: Record<string, string> = {
  lead: "/workspace/leads",
  prospect: "/workspace/leads",
  vehicle_listing: "/workspace/inventory",
  test_drive_booking: "/workspace/test-drives",
  follow_up_task: "/workspace/leads",
  action_proposal: "/workspace/leads",
  policy_document: "/workspace/policies",
  agent_run: "/workspace/traces",
};

const SAFE_FIELD_NAME_RE = /^[a-z][a-z0-9_]{0,63}$/;
const UNSAFE_VALUE_RE =
  /(<\s*script|javascript:|onerror\s*=|onload\s*=|https?:\/\/|file:\/\/|ftp:\/\/|\.\.\/|\.\.\\|\bdrop\s+table\b|\bdelete\s+from\b|\bunion\s+select\b)/i;

const safeString = (maxLen: number) =>
  z
    .string()
    .max(maxLen)
    .refine((value) => !UNSAFE_VALUE_RE.test(value), {
      message: "Unsafe content rejected.",
    });

export const structuredUiCommandSchema = z
  .object({
    command: z.enum(ALLOWED_UI_COMMANDS),
    dashboard: z.string().nullable().optional(),
    entity_type: z.string().nullable().optional(),
    entity_id: z.number().int().positive().nullable().optional(),
    field_name: z.string().regex(SAFE_FIELD_NAME_RE).nullable().optional(),
    filters: z
      .record(
        z.string().regex(SAFE_FIELD_NAME_RE),
        z.union([safeString(120), z.number().finite(), z.boolean()]),
      )
      .optional(),
    query_text: safeString(200).nullable().optional(),
    requires_human_confirmation: z.boolean().default(false),
  })
  .strict()
  .superRefine((cmd, ctx) => {
    if (cmd.dashboard && !(cmd.dashboard in ALLOWED_DASHBOARD_ROUTES)) {
      ctx.addIssue({ code: "custom", message: "Dashboard is not in the allowlist." });
    }
    if (cmd.entity_type && !(cmd.entity_type in ENTITY_ROUTE_PREFIX)) {
      ctx.addIssue({ code: "custom", message: "Entity type is not in the allowlist." });
    }
    if (cmd.command === "OPEN_DASHBOARD" && !cmd.dashboard) {
      ctx.addIssue({ code: "custom", message: "OPEN_DASHBOARD requires a dashboard." });
    }
    if (
      (cmd.command === "NAVIGATE_RECORD" ||
        cmd.command === "SELECT_RECORD" ||
        cmd.command === "OPEN_TIMELINE") &&
      (!cmd.entity_type || !cmd.entity_id)
    ) {
      ctx.addIssue({ code: "custom", message: "Command requires entity_type and entity_id." });
    }
    if (cmd.command === "HIGHLIGHT_FIELD" && !cmd.field_name) {
      ctx.addIssue({ code: "custom", message: "HIGHLIGHT_FIELD requires field_name." });
    }
    if (
      (cmd.command === "REQUEST_APPROVAL" || cmd.command === "REJECT_PROPOSAL") &&
      !cmd.entity_id
    ) {
      ctx.addIssue({ code: "custom", message: "Proposal command requires entity_id." });
    }
  });

export interface CommandDispatchHandlers {
  navigate: (to: string) => void;
  refreshActiveView: () => void;
  requireHumanConfirmation: (command: StructuredUICommand, summary: string) => void;
  highlightField: (fieldName: string | null, entityId?: number | null) => void;
  cancelInteraction: () => void;
  currentPath: string;
}

export type DispatchOutcome =
  | { status: "executed"; summary: string }
  | { status: "confirmation_required"; summary: string }
  | { status: "blocked"; reason: string };

function buildQueryParams(
  base: Record<string, string | number | boolean | null | undefined>,
  extra?: Record<string, string | number | boolean>,
): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(base)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  if (extra) {
    for (const [key, value] of Object.entries(extra)) {
      params.set(key, String(value));
    }
  }
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

/**
 * Client-side allowlist firewall for Agent Savitar UI commands.
 * Approval/rejection commands NEVER mutate data directly — they always pause
 * in human confirmation mode.
 */
export function dispatchSavitarCommand(
  rawCommand: unknown,
  handlers: CommandDispatchHandlers,
): DispatchOutcome {
  const parsed = structuredUiCommandSchema.safeParse(rawCommand);
  if (!parsed.success) {
    return {
      status: "blocked",
      reason: "Savitar blocked an unrecognized or unsafe workspace command.",
    };
  }

  const cmd = parsed.data;

  // Hard human-in-the-loop gate: voice/AI commands never auto-approve or auto-reject.
  if (
    cmd.command === "REQUEST_APPROVAL" ||
    cmd.command === "REJECT_PROPOSAL" ||
    cmd.requires_human_confirmation
  ) {
    const verb = cmd.command === "REJECT_PROPOSAL" ? "reject" : "review and approve";
    const summary = cmd.entity_id
      ? `Paused for your confirmation to ${verb} proposal #${cmd.entity_id}.`
      : "Paused for your explicit human confirmation.";
    handlers.requireHumanConfirmation(
      { ...cmd, requires_human_confirmation: true },
      summary,
    );
    return { status: "confirmation_required", summary };
  }

  switch (cmd.command) {
    case "OPEN_DASHBOARD": {
      const target = ALLOWED_DASHBOARD_ROUTES[cmd.dashboard ?? ""] ?? "/workspace/leads";
      handlers.navigate(target);
      return { status: "executed", summary: "Opened requested workspace view." };
    }
    case "GET_BUSINESS_INSIGHTS": {
      handlers.navigate("/workspace/owner");
      return { status: "executed", summary: "Opened Owner Command Centre for today’s summary." };
    }
    case "NAVIGATE_RECORD":
    case "OPEN_TIMELINE": {
      const prefix = ENTITY_ROUTE_PREFIX[cmd.entity_type ?? ""] ?? "/workspace/leads";
      if (cmd.entity_type === "lead" || cmd.entity_type === "agent_run") {
        handlers.navigate(`${prefix}/${cmd.entity_id}`);
      } else {
        handlers.navigate(`${prefix}?selected=${cmd.entity_id}`);
      }
      return { status: "executed", summary: `Opened ${cmd.entity_type?.replace(/_/g, " ")} #${cmd.entity_id}.` };
    }
    case "SELECT_RECORD": {
      const prefix = ENTITY_ROUTE_PREFIX[cmd.entity_type ?? ""] ?? handlers.currentPath.split("?")[0] ?? "/workspace/leads";
      handlers.navigate(`${prefix}?selected=${cmd.entity_id}`);
      handlers.highlightField(null, cmd.entity_id ?? null);
      return { status: "executed", summary: `Highlighted record #${cmd.entity_id}.` };
    }
    case "SEARCH_LEADS": {
      const qs = buildQueryParams({ q: cmd.query_text }, cmd.filters);
      handlers.navigate(`/workspace/leads${qs}`);
      return { status: "executed", summary: "Updated lead filters." };
    }
    case "SEARCH_INVENTORY": {
      const qs = buildQueryParams({ q: cmd.query_text }, cmd.filters);
      handlers.navigate(`/workspace/inventory${qs}`);
      return { status: "executed", summary: "Updated vehicle inventory filters." };
    }
    case "APPLY_FILTER": {
      const basePath = handlers.currentPath.split("?")[0] || "/workspace/leads";
      const qs = buildQueryParams({}, cmd.filters);
      handlers.navigate(`${basePath}${qs}`);
      return { status: "executed", summary: "Applied filters to the current view." };
    }
    case "HIGHLIGHT_FIELD": {
      handlers.highlightField(cmd.field_name ?? null, cmd.entity_id ?? null);
      return { status: "executed", summary: `Highlighted field "${cmd.field_name?.replace(/_/g, " ")}".` };
    }
    case "SHOW_EVIDENCE":
    case "SHOW_RECOMMENDATION":
    case "SHOW_PROPOSAL": {
      const section =
        cmd.command === "SHOW_EVIDENCE"
          ? "evidence"
          : cmd.command === "SHOW_RECOMMENDATION"
            ? "recommendation"
            : "proposal";
      handlers.highlightField(section, cmd.entity_id ?? null);
      return { status: "executed", summary: `Focused the ${section} section.` };
    }
    case "REFRESH_VIEW": {
      handlers.refreshActiveView();
      return { status: "executed", summary: "Refreshed live records." };
    }
    case "CANCEL_INTERACTION": {
      handlers.cancelInteraction();
      return { status: "executed", summary: "Cancelled current interaction." };
    }
  }
}
