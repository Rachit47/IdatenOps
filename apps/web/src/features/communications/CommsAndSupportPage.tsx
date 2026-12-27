import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { commsAndPoliciesApi } from "@/lib/api/endpoints/commsAndPoliciesApi";
import { asClientError, makeClientError } from "@/lib/api/errorMapper";
import { formatDateTimeIst } from "@/lib/formatters/datetime";
import {
  COMM_CHANNEL_LABELS,
  DELIVERY_STATUS_LABELS,
  formatLabel,
} from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import type { CommChannel, DeliveryStatus } from "@/types/operations";

const DELIVERY_TONE: Record<DeliveryStatus, BadgeTone> = {
  queued: "warning",
  sent: "info",
  delivered: "success",
  failed: "danger",
  blocked_consent: "danger",
  blocked_opt_out: "danger",
  escalated: "warning",
};

function createIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `msg-${crypto.randomUUID()}`;
  }
  return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function CommsAndSupportPage(): ReactNode {
  const queryClient = useQueryClient();
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const canRead = hasPermission("comms.read");
  const canSend = hasPermission("comms.send");

  const [prospectIdInput, setProspectIdInput] = useState("");
  const [activeProspectId, setActiveProspectId] = useState<number | null>(null);
  const [channel, setChannel] = useState<CommChannel>("whatsapp_business");
  const [templateCode, setTemplateCode] = useState("");
  const [recipientHandle, setRecipientHandle] = useState("");
  const [leadIdInput, setLeadIdInput] = useState("");
  const [variablesJson, setVariablesJson] = useState("{}");
  const [actionError, setActionError] = useState<AppClientError | null>(null);

  const [optOutOpen, setOptOutOpen] = useState(false);
  const [optOutChannel, setOptOutChannel] = useState<CommChannel | "all">("all");
  const [optOutReason, setOptOutReason] = useState("");

  const historyQuery = useQuery({
    queryKey: ["comms", "history", activeProspectId],
    queryFn: () => commsAndPoliciesApi.getCommunicationHistory(activeProspectId ?? 0, 50),
    enabled: canRead && activeProspectId !== null && activeProspectId > 0,
  });

  const dispatchMutation = useMutation({
    mutationFn: async () => {
      const prospectId = Number(prospectIdInput);
      if (!Number.isInteger(prospectId) || prospectId <= 0) {
        throw makeClientError({
          status: 422,
          code: "invalid_prospect_id",
          title: "Enter a prospect ID",
          message: "Prospect ID must be a positive whole number.",
        });
      }
      if (templateCode.trim().length < 2 || !recipientHandle.trim()) {
        throw makeClientError({
          status: 422,
          code: "validation_error",
          title: "Missing message details",
          message: "Enter both an approved template code and recipient address/number.",
        });
      }
      let parsedVars: Record<string, string> = {};
      try {
        const raw = JSON.parse(variablesJson || "{}") as unknown;
        if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
          throw new Error("Variables must be a JSON object.");
        }
        for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
          parsedVars[k] = String(v ?? "");
        }
      } catch {
        throw makeClientError({
          status: 422,
          code: "invalid_variables",
          title: "Check template variables",
          message: "Template variables must be valid JSON key/value pairs (e.g. {\"name\":\"Aarav\"}).",
        });
      }
      const parsedLeadId = leadIdInput.trim() ? Number(leadIdInput.trim()) : undefined;
      return commsAndPoliciesApi.dispatchMessage({
        prospect_id: prospectId,
        lead_id: parsedLeadId && parsedLeadId > 0 ? parsedLeadId : undefined,
        channel,
        template_code: templateCode.trim(),
        recipient_handle: recipientHandle.trim(),
        variables: parsedVars,
        idempotency_key: createIdempotencyKey(),
      });
    },
    onSuccess: (record) => {
      setActionError(null);
      setActiveProspectId(record.prospect_id);
      void queryClient.invalidateQueries({ queryKey: ["comms", "history", record.prospect_id] });
      const tone =
        record.delivery_status === "sent" || record.delivery_status === "delivered"
          ? "success"
          : record.delivery_status.startsWith("blocked")
            ? "warning"
            : "info";
      pushToast({
        title: `Message ${formatLabel(DELIVERY_STATUS_LABELS, record.delivery_status)}`,
        description: `Channel: ${formatLabel(COMM_CHANNEL_LABELS, record.channel)}${record.replayed ? " (idempotent replay)" : ""}.`,
        tone,
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const optOutMutation = useMutation({
    mutationFn: () => {
      const prospectId = Number(prospectIdInput);
      if (!Number.isInteger(prospectId) || prospectId <= 0) {
        throw makeClientError({
          status: 422,
          code: "invalid_prospect_id",
          title: "Enter a prospect ID",
          message: "Enter the buyer's prospect ID before recording an opt-out.",
        });
      }
      return commsAndPoliciesApi.recordOptOut({
        prospect_id: prospectId,
        channel: optOutChannel,
        reason: optOutReason,
      });
    },
    onSuccess: () => {
      setOptOutOpen(false);
      setActionError(null);
      setOptOutReason("");
      pushToast({
        title: "Opt-out recorded",
        description: "Future automated messages on the selected channel will be blocked.",
        tone: "warning",
      });
    },
    onError: (err) => {
      setOptOutOpen(false);
      setActionError(asClientError(err));
    },
  });

  const handleLoadHistory = (event: FormEvent): void => {
    event.preventDefault();
    const numeric = Number(prospectIdInput);
    if (Number.isInteger(numeric) && numeric > 0) {
      setActionError(null);
      setActiveProspectId(numeric);
    }
  };

  return (
    <section aria-labelledby="comms-heading">
      <div className="page-header">
        <div>
          <h1 id="comms-heading">Communications & Support</h1>
          <p>
            Send approved official-channel messages (WhatsApp Business, Email, SMS) with automatic consent and opt-out gates.
          </p>
        </div>
        <div className="page-actions">
          {canSend ? (
            <button
              type="button"
              className="btn btn-danger"
              disabled={!prospectIdInput.trim()}
              onClick={() => setOptOutOpen(true)}
            >
              <Icon name="blocked" size={16} />
              Record opt-out
            </button>
          ) : null}
        </div>
      </div>

      <div className="alert-banner alert-banner-info" style={{ marginBottom: "16px" }}>
        <span>
          Template directory, opt-out registry list, and staff support ticket queue are not yet exposed on <span className="mono">/api/v1/*</span>. You can dispatch approved templates, record opt-outs, and inspect any buyer’s message history below.
        </span>
      </div>

      <ErrorBanner error={actionError} />

      <div className="review-split" style={{ marginTop: actionError ? "16px" : 0 }}>
        <div style={{ display: "grid", gap: "16px" }}>
          <form className="filter-bar" onSubmit={handleLoadHistory} style={{ marginBottom: 0 }}>
            <label className="field" style={{ flex: "1 1 200px" }}>
              <span className="visually-hidden">Prospect ID</span>
              <input
                className="input"
                type="number"
                min={1}
                placeholder="Enter Prospect ID to inspect history…"
                value={prospectIdInput}
                onChange={(e) => setProspectIdInput(e.target.value)}
              />
            </label>
            <button type="submit" className="btn btn-primary" disabled={!canRead || !prospectIdInput.trim()}>
              <Icon name="search" size={16} />
              Load history
            </button>
          </form>

          <div className="table-card">
            {!canRead ? (
              <div style={{ padding: "24px" }}>
                <EmptyState
                  icon="lock"
                  title="Communication history restricted"
                  description="Your account needs permission to view dealership communication logs."
                />
              </div>
            ) : activeProspectId === null ? (
              <div style={{ padding: "24px" }}>
                <EmptyState
                  icon="channel"
                  title="Look up a buyer's delivery history"
                  description="Enter a Prospect ID above to view sent messages, consent blocks, and escalations."
                />
              </div>
            ) : historyQuery.isError ? (
              <div style={{ padding: "16px" }}>
                <ErrorBanner
                  error={asClientError(historyQuery.error)}
                  onRetry={() => void historyQuery.refetch()}
                />
              </div>
            ) : historyQuery.isLoading ? (
              <div style={{ padding: "16px" }}>
                <SkeletonTable rows={4} columns={4} />
              </div>
            ) : !historyQuery.data || historyQuery.data.length === 0 ? (
              <div style={{ padding: "24px" }}>
                <EmptyState
                  icon="channel"
                  title="No messages recorded"
                  description={`No outgoing messages have been logged for Prospect #${activeProspectId}.`}
                />
              </div>
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Time (IST)</th>
                    <th>Channel & Template</th>
                    <th>Recipient</th>
                    <th>Delivery Status</th>
                  </tr>
                </thead>
                <tbody>
                  {historyQuery.data.map((msg) => (
                    <tr key={msg.comm_message_id}>
                      <td style={{ whiteSpace: "nowrap", fontSize: "13px" }}>
                        {formatDateTimeIst(msg.sent_at_utc ?? msg.delivered_at_utc)}
                      </td>
                      <td>
                        <div style={{ fontWeight: 500 }}>
                          {formatLabel(COMM_CHANNEL_LABELS, msg.channel)}
                        </div>
                        <div className="mono" style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                          {msg.template_code}
                        </div>
                      </td>
                      <td style={{ fontSize: "13px" }}>{msg.recipient_handle ?? "—"}</td>
                      <td>
                        <div style={{ display: "grid", gap: "4px" }}>
                          <StatusBadge
                            label={formatLabel(DELIVERY_STATUS_LABELS, msg.delivery_status)}
                            tone={DELIVERY_TONE[msg.delivery_status]}
                          />
                          {msg.error_code ? (
                            <span style={{ fontSize: "12px", color: "var(--color-status-failed-fg)" }}>
                              Reason: {formatLabel({}, msg.error_code)}
                            </span>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>

        <aside className="sticky-drawer" aria-label="Dispatch official message">
          <div className="surface-card" style={{ padding: "18px", display: "grid", gap: "10px" }}>
            <h2 style={{ margin: 0, font: "600 15px/1.3 var(--font-family-display)" }}>
              Send Official Message
            </h2>
            <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
              Messages use idempotency keys and fail closed when consent is missing or a buyer has opted out.
            </p>
            {canSend ? (
              <>
                <label className="field">
                  <span>Channel</span>
                  <select
                    className="select"
                    value={channel}
                    onChange={(e) => setChannel(e.target.value as CommChannel)}
                  >
                    <option value="whatsapp_business">WhatsApp Business</option>
                    <option value="email">Email</option>
                    <option value="sms">SMS</option>
                    <option value="in_app">In-app</option>
                  </select>
                </label>
                <label className="field">
                  <span>Template code</span>
                  <input
                    className="input mono"
                    placeholder="test_drive_reminder_v1"
                    value={templateCode}
                    onChange={(e) => setTemplateCode(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>Recipient handle (phone or email)</span>
                  <input
                    className="input"
                    placeholder="+919876543210 or buyer@example.in"
                    value={recipientHandle}
                    onChange={(e) => setRecipientHandle(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>Lead ID (optional)</span>
                  <input
                    className="input"
                    type="number"
                    min={1}
                    value={leadIdInput}
                    onChange={(e) => setLeadIdInput(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>Template variables (JSON)</span>
                  <textarea
                    className="textarea mono"
                    rows={3}
                    value={variablesJson}
                    onChange={(e) => setVariablesJson(e.target.value)}
                  />
                </label>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={dispatchMutation.isPending}
                  onClick={() => dispatchMutation.mutate()}
                >
                  <Icon name="send" size={16} />
                  {dispatchMutation.isPending ? "Sending…" : "Dispatch message"}
                </button>
              </>
            ) : (
              <p style={{ margin: 0, fontSize: "13px", color: "var(--color-status-failed-fg)" }}>
                Your account cannot send official customer messages.
              </p>
            )}
          </div>
        </aside>
      </div>

      <ConfirmDialog
        open={optOutOpen}
        title={`Record opt-out for Prospect #${prospectIdInput}?`}
        description="Blocks future automated outreach on the selected channel and writes an audit record."
        confirmLabel="Confirm opt-out"
        tone="danger"
        isBusy={optOutMutation.isPending}
        onCancel={() => setOptOutOpen(false)}
        onConfirm={() => optOutMutation.mutate()}
      >
        <label className="field">
          <span>Channel</span>
          <select
            className="select"
            value={optOutChannel}
            onChange={(e) => setOptOutChannel(e.target.value as CommChannel | "all")}
          >
            <option value="all">All channels</option>
            <option value="whatsapp_business">WhatsApp Business</option>
            <option value="email">Email</option>
            <option value="sms">SMS</option>
            <option value="in_app">In-app</option>
          </select>
        </label>
        <label className="field">
          <span>Reason (optional)</span>
          <input
            className="input"
            placeholder="Buyer requested no further messages"
            value={optOutReason}
            onChange={(e) => setOptOutReason(e.target.value)}
          />
        </label>
      </ConfirmDialog>
    </section>
  );
}
