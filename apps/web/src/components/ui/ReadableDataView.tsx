import type { ReactNode } from "react";
import {
  BOOKING_STATUS_LABELS,
  COMM_CHANNEL_LABELS,
  CONFIRMATION_STATUS_LABELS,
  CONTACT_PERMISSION_LABELS,
  DELIVERY_STATUS_LABELS,
  formatLabel,
  IDENTITY_TYPE_LABELS,
  INSPECTION_STATUS_LABELS,
  LEAD_STAGE_LABELS,
  LISTING_STATUS_LABELS,
  POLICY_AUDIENCE_LABELS,
  POLICY_STATUS_LABELS,
  PROPOSAL_ACTION_LABELS,
  PROPOSAL_STATUS_LABELS,
  TASK_STATUS_LABELS,
  WORKFLOW_CONTROL_STATE_LABELS,
} from "@/lib/formatters/labels";

const ALL_ENUM_LABELS: Record<string, string> = {
  ...LEAD_STAGE_LABELS,
  ...CONTACT_PERMISSION_LABELS,
  ...INSPECTION_STATUS_LABELS,
  ...LISTING_STATUS_LABELS,
  ...BOOKING_STATUS_LABELS,
  ...CONFIRMATION_STATUS_LABELS,
  ...PROPOSAL_STATUS_LABELS,
  ...PROPOSAL_ACTION_LABELS,
  ...TASK_STATUS_LABELS,
  ...COMM_CHANNEL_LABELS,
  ...DELIVERY_STATUS_LABELS,
  ...POLICY_STATUS_LABELS,
  ...POLICY_AUDIENCE_LABELS,
  ...WORKFLOW_CONTROL_STATE_LABELS,
  ...IDENTITY_TYPE_LABELS,
};

const FIELD_LABEL_OVERRIDES: Record<string, string> = {
  is_published: "Published to buyer portal",
  listing_status: "Availability status",
  inspection_status: "Inspection status",
  asking_price: "Asking price",
  stock_number: "Stock number",
  location_id: "Branch ID",
  lead_code: "Lead code",
  stage: "Lead stage",
  assigned_team_member_id: "Assigned staff ID",
  preferred_contact_channel: "Preferred channel",
  contact_permission: "Contact permission",
  default_autonomy_level: "Default autonomy level",
  proposal_ttl_minutes: "Proposal expiry (minutes)",
  require_approval_for_comms: "Require approval for messages",
  enabled_channels: "Enabled channels",
};

export function humanizeFieldKey(key: string): string {
  const override = FIELD_LABEL_OVERRIDES[key];
  if (override) return override;
  const spaced = key.replace(/[_.-]+/g, " ").trim();
  return spaced ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : "Field";
}

function formatReadableValue(value: unknown): string {
  if (value === null || value === undefined || value === "") {
    return "—";
  }
  if (typeof value === "boolean") {
    return value ? "Yes" : "No";
  }
  if (typeof value === "number") {
    return Number.isInteger(value) ? value.toLocaleString("en-IN") : String(value);
  }
  if (typeof value === "string") {
    if (/^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(value) && value in ALL_ENUM_LABELS) {
      return formatLabel(ALL_ENUM_LABELS, value);
    }
    return value;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return "None";
    return value.map((item) => formatReadableValue(item)).join(", ");
  }
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) return "None";
    return entries
      .map(([k, v]) => `${humanizeFieldKey(k)}: ${formatReadableValue(v)}`)
      .join(" · ");
  }
  return String(value);
}

interface KeyValueListProps {
  data: Record<string, unknown> | null | undefined;
  emptyLabel?: string;
}

export function KeyValueList({
  data,
  emptyLabel = "No details recorded.",
}: KeyValueListProps): ReactNode {
  if (!data || Object.keys(data).length === 0) {
    return (
      <p style={{ margin: 0, fontSize: "12px", color: "var(--color-text-secondary)" }}>
        {emptyLabel}
      </p>
    );
  }
  const entries = Object.entries(data);
  return (
    <dl
      style={{
        display: "grid",
        gridTemplateColumns: "minmax(120px, max-content) 1fr",
        gap: "4px 12px",
        margin: 0,
        padding: "8px 10px",
        borderRadius: "var(--radius-sm)",
        background: "var(--color-bg-canvas)",
        border: "1px solid var(--color-border-subtle)",
        fontSize: "12px",
        lineHeight: 1.45,
      }}
    >
      {entries.map(([key, value]) => (
        <div key={key} style={{ display: "contents" }}>
          <dt style={{ fontWeight: 600, color: "var(--color-text-secondary)" }}>
            {humanizeFieldKey(key)}
          </dt>
          <dd style={{ margin: 0, wordBreak: "break-word" }}>
            {formatReadableValue(value)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

interface StateDiffTableProps {
  before: Record<string, unknown> | null | undefined;
  after: Record<string, unknown> | null | undefined;
}

export function StateDiffTable({ before, after }: StateDiffTableProps): ReactNode {
  const hasBefore = Boolean(before && Object.keys(before).length > 0);
  const hasAfter = Boolean(after && Object.keys(after).length > 0);

  if (!hasBefore && !hasAfter) {
    return (
      <p style={{ margin: 0, fontSize: "12px", color: "var(--color-text-secondary)" }}>
        No field changes recorded.
      </p>
    );
  }

  if (!hasBefore && hasAfter) {
    return <KeyValueList data={after} />;
  }

  if (hasBefore && !hasAfter) {
    return <KeyValueList data={before} />;
  }

  const keys = Array.from(
    new Set([
      ...Object.keys(before ?? {}),
      ...Object.keys(after ?? {}),
    ]),
  );

  return (
    <div
      style={{
        overflowX: "auto",
        borderRadius: "var(--radius-sm)",
        border: "1px solid var(--color-border-subtle)",
        background: "var(--color-bg-canvas)",
      }}
    >
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "12px" }}>
        <thead>
          <tr style={{ borderBottom: "1px solid var(--color-border-subtle)", textAlign: "left" }}>
            <th style={{ padding: "6px 8px", color: "var(--color-text-secondary)", fontWeight: 600 }}>Field</th>
            <th style={{ padding: "6px 8px", color: "var(--color-text-secondary)", fontWeight: 600 }}>Previous</th>
            <th style={{ padding: "6px 8px", color: "var(--color-text-secondary)", fontWeight: 600 }}>New</th>
          </tr>
        </thead>
        <tbody>
          {keys.map((key) => {
            const prevText = formatReadableValue(before?.[key]);
            const nextText = formatReadableValue(after?.[key]);
            const changed = prevText !== nextText;
            return (
              <tr key={key} style={{ borderBottom: "1px solid var(--color-border-subtle)" }}>
                <td style={{ padding: "6px 8px", fontWeight: 600, whiteSpace: "nowrap" }}>
                  {humanizeFieldKey(key)}
                </td>
                <td style={{ padding: "6px 8px", color: "var(--color-text-secondary)", wordBreak: "break-word" }}>
                  {prevText}
                </td>
                <td
                  style={{
                    padding: "6px 8px",
                    fontWeight: changed ? 600 : 400,
                    wordBreak: "break-word",
                  }}
                >
                  {nextText}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
