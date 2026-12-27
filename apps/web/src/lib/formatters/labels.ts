/**
 * Single source of truth converting backend enum values into plain dealership English.
 * Never render raw snake_case enum keys directly in the UI.
 */

export const LEAD_STAGE_LABELS: Record<string, string> = {
  new: "New",
  attempted_contact: "Attempted contact",
  contacted: "Contacted",
  qualified: "Qualified",
  test_drive_requested: "Test drive requested",
  negotiation: "Negotiation",
  won: "Won",
  lost: "Lost",
  invalid: "Invalid",
};

export const CONTACT_PERMISSION_LABELS: Record<string, string> = {
  permitted: "Contact allowed",
  unknown: "Permission unknown",
  do_not_contact: "Do not contact",
  not_permitted: "Not permitted",
  denied: "Denied",
};

export const INSPECTION_STATUS_LABELS: Record<string, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  needs_review: "Needs review",
  passed: "Passed",
  failed: "Failed",
};

export const LISTING_STATUS_LABELS: Record<string, string> = {
  available: "Available",
  reserved: "Reserved",
  checked_out: "Out on test drive",
  sold: "Sold",
  withdrawn: "Withdrawn",
};

export const BOOKING_STATUS_LABELS: Record<string, string> = {
  scheduled: "Scheduled",
  checked_out: "Checked out",
  returned: "Returned",
  completed: "Completed",
  cancelled: "Cancelled",
  no_show: "No-show",
};

export const CONFIRMATION_STATUS_LABELS: Record<string, string> = {
  not_recorded: "Not confirmed",
  confirmed: "Confirmed",
  declined: "Declined",
  unreachable: "Unreachable",
};

export const PROPOSAL_STATUS_LABELS: Record<string, string> = {
  pending: "Awaiting decision",
  approved: "Approved",
  rejected: "Rejected",
  expired: "Expired",
  stale: "Needs fresh check",
  executed: "Completed",
  not_executed: "Not completed",
};

export const PROPOSAL_ACTION_LABELS: Record<string, string> = {
  create_follow_up_task: "Create follow-up task",
  book_test_drive: "Book test drive",
  send_communication: "Send customer message",
};

export const TASK_STATUS_LABELS: Record<string, string> = {
  open: "Open",
  in_progress: "In progress",
  completed: "Completed",
  cancelled: "Cancelled",
};

export const COMM_CHANNEL_LABELS: Record<string, string> = {
  whatsapp_business: "WhatsApp Business",
  email: "Email",
  sms: "SMS",
  in_app: "In-app",
  unknown: "Not set",
};

export const DELIVERY_STATUS_LABELS: Record<string, string> = {
  queued: "Queued",
  sent: "Sent",
  delivered: "Delivered",
  failed: "Failed",
  blocked_consent: "Blocked — No consent",
  blocked_opt_out: "Blocked — Opted out",
  escalated: "Escalated to staff",
};

export const POLICY_STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  in_review: "In review",
  approved: "Approved",
  superseded: "Superseded",
  archived: "Archived",
  rejected: "Rejected",
};

export const POLICY_AUDIENCE_LABELS: Record<string, string> = {
  internal: "Staff only",
  customer_public: "Public buyers",
  both: "Staff & buyers",
};

export const WORKFLOW_CONTROL_STATE_LABELS: Record<string, string> = {
  active: "Active",
  paused: "Paused",
  restricted: "Restricted",
};

export const IDENTITY_TYPE_LABELS: Record<string, string> = {
  platform_admin: "Platform Admin",
  dealership_owner: "Dealership Owner",
  dealership_admin: "Dealership Staff",
  customer: "Buyer",
  ai_agent: "AI Agent",
  system: "Automated System",
};

export const PERMISSION_LABELS: Record<string, string> = {
  "platform.manage": "Platform administration",
  "tenant.manage": "Dealership settings",
  "users.read": "View team members",
  "users.manage": "Manage team & invites",
  "locations.read": "View branches",
  "locations.manage": "Manage branches",
  "teams.manage": "Manage teams",
  "leads.read": "View leads",
  "leads.write": "Create & update leads",
  "leads.assign": "Assign leads",
  "inventory.read": "View vehicles",
  "inventory.write": "Manage vehicles",
  "tasks.read": "View follow-up tasks",
  "tasks.write": "Manage follow-up tasks",
  "bookings.read": "View test drives",
  "bookings.write": "Schedule test drives",
  "bookings.lifecycle": "Check out & return vehicles",
  "proposals.read": "View proposals",
  "proposals.approve": "Approve or reject proposals",
  "comms.read": "View communication history",
  "comms.send": "Send official messages",
  "comms.configure": "Configure messaging channels",
  "policies.read": "View dealership policies",
  "policies.manage": "Approve & publish policies",
  "reports.read": "View business reports",
  "owner.dashboard": "Owner command centre",
  "ai.invoke": "Use Agent Savitar",
  "ai.govern": "Control AI autonomy & kill switches",
  "ai.memory.read": "View Savitar memory",
  "ai.memory.write": "Update Savitar memory",
  "audit.read": "View audit trail",
  "observability.read": "View system telemetry",
  "customer.self": "Buyer portal access",
};

export const STREAM_EVENT_LABELS: Record<string, string> = {
  run_started: "Run started",
  intent_identified: "Request understood",
  plan_created: "Plan prepared",
  step_started: "Step in progress",
  tool_started: "Checking dealership records",
  tool_completed: "Records checked",
  evidence_found: "Policy evidence found",
  decision_ready: "Summary ready",
  navigation_requested: "Updating view",
  proposal_created: "Proposal drafted",
  approval_required: "Waiting for human decision",
  action_executed: "Action confirmed by server",
  run_completed: "Completed",
  run_failed: "Stopped with error",
};

export function formatLabel(
  dictionary: Record<string, string>,
  rawValue: string | null | undefined,
  fallback = "Unknown",
): string {
  if (!rawValue) return fallback;
  const known = dictionary[rawValue];
  if (known) return known;
  // Safe human-readable fallback that strips underscores/dots rather than leaking code tokens.
  const words = rawValue
    .trim()
    .replace(/[._-]+/g, " ")
    .replace(/\s+/g, " ");
  if (!words) return fallback;
  return words.charAt(0).toUpperCase() + words.slice(1).toLowerCase();
}
