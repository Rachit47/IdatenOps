import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { proposalsAndAuditApi } from "@/lib/api/endpoints/proposalsAndAuditApi";
import { formatDateTimeIst } from "@/lib/formatters/datetime";
import { formatLabel } from "@/lib/formatters/labels";
import type { AppClientError } from "@/types/api";

const ACTOR_LABELS: Record<string, string> = {
  human: "Human staff",
  operator: "Operator",
  ai_agent: "AI Agent",
  system: "Automated system",
};

const OUTCOME_TONE: Record<string, BadgeTone> = {
  success: "success",
  rejected: "warning",
  blocked: "danger",
  failed: "danger",
  escalated: "warning",
};

export function AgentActivityPage(): ReactNode {
  const [targetType, setTargetType] = useState("");
  const [targetIdInput, setTargetIdInput] = useState("");
  const [actorType, setActorType] = useState("");
  const [limit, setLimit] = useState(50);

  const parsedTargetId =
    targetIdInput.trim() && Number(targetIdInput.trim()) > 0
      ? Number(targetIdInput.trim())
      : undefined;

  const auditQuery = useQuery({
    queryKey: ["audit", "events", { targetType, parsedTargetId, actorType, limit }],
    queryFn: () =>
      proposalsAndAuditApi.listAuditEvents({
        target_type: targetType || undefined,
        target_id: parsedTargetId,
        actor_type: actorType || undefined,
        limit,
      }),
  });

  return (
    <section aria-labelledby="activity-heading">
      <div className="page-header">
        <div>
          <h1 id="activity-heading">Activity & Audit Ledger</h1>
          <p>
            Append-only log of human decisions, Agent Savitar actions, and safety blocks across your dealership.
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn" onClick={() => void auditQuery.refetch()}>
            <Icon name="refresh" size={16} />
            Refresh
          </button>
        </div>
      </div>

      <div className="filter-bar" role="search" aria-label="Filter audit events">
        <select
          className="select"
          style={{ width: "auto", minWidth: "180px" }}
          aria-label="Filter by actor type"
          value={actorType}
          onChange={(e) => setActorType(e.target.value)}
        >
          <option value="">All actors</option>
          <option value="human">Human staff</option>
          <option value="ai_agent">AI Agent</option>
          <option value="system">Automated system</option>
          <option value="operator">Operator</option>
        </select>

        <input
          className="input"
          style={{ width: "200px" }}
          placeholder="Record type (e.g. lead)"
          aria-label="Filter by record type"
          value={targetType}
          onChange={(e) => setTargetType(e.target.value)}
        />

        <input
          className="input"
          style={{ width: "140px" }}
          type="number"
          min={1}
          placeholder="Record ID"
          aria-label="Filter by record ID"
          value={targetIdInput}
          onChange={(e) => setTargetIdInput(e.target.value)}
        />

        <select
          className="select"
          style={{ width: "auto" }}
          aria-label="Max rows"
          value={limit}
          onChange={(e) => setLimit(Number(e.target.value))}
        >
          <option value={25}>25 entries</option>
          <option value={50}>50 entries</option>
          <option value={100}>100 entries</option>
          <option value={200}>200 entries</option>
        </select>
      </div>

      {auditQuery.isError ? (
        <ErrorBanner
          error={auditQuery.error as unknown as AppClientError}
          onRetry={() => void auditQuery.refetch()}
        />
      ) : null}

      <div className="table-card" style={{ marginTop: auditQuery.isError ? "16px" : 0 }}>
        {auditQuery.isLoading ? (
          <div style={{ padding: "16px" }}>
            <SkeletonTable rows={6} columns={5} />
          </div>
        ) : !auditQuery.data || auditQuery.data.length === 0 ? (
          <div style={{ padding: "24px" }}>
            <EmptyState
              icon="ledger"
              title="No audit events match"
              description="Adjust your actor or record filters to inspect earlier activity."
            />
          </div>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Time (IST)</th>
                <th>Actor</th>
                <th>Action</th>
                <th>Target</th>
                <th>Outcome & Diff</th>
              </tr>
            </thead>
            <tbody>
              {auditQuery.data.map((entry) => {
                const hasDiff = entry.before_state !== null || entry.after_state !== null;
                return (
                  <tr key={entry.audit_log_id}>
                    <td style={{ whiteSpace: "nowrap", fontSize: "13px" }}>
                      {formatDateTimeIst(entry.created_at_utc)}
                    </td>
                    <td>
                      <div style={{ fontWeight: 500 }}>{entry.actor_label}</div>
                      <StatusBadge
                        label={formatLabel(ACTOR_LABELS, entry.actor_type)}
                        tone={entry.actor_type === "ai_agent" ? "agent" : "neutral"}
                      />
                    </td>
                    <td>
                      <div style={{ fontWeight: 500 }}>{formatLabel({}, entry.action_name)}</div>
                      {entry.capability_name ? (
                        <div style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                          Capability: {formatLabel({}, entry.capability_name)}
                        </div>
                      ) : null}
                    </td>
                    <td style={{ fontSize: "13px" }}>
                      {formatLabel({}, entry.target_type)}
                      {entry.target_id !== null ? ` #${entry.target_id}` : ""}
                    </td>
                    <td>
                      <div style={{ display: "grid", gap: "6px" }}>
                        <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
                          <StatusBadge
                            label={formatLabel({}, entry.action_outcome)}
                            tone={OUTCOME_TONE[entry.action_outcome] ?? "neutral"}
                          />
                          {entry.approval_ref ? (
                            <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                              Approval: {entry.approval_ref}
                            </span>
                          ) : null}
                        </div>
                        {hasDiff ? (
                          <details>
                            <summary style={{ fontSize: "12px", cursor: "pointer", color: "var(--color-text-secondary)" }}>
                              View before / after changes
                            </summary>
                            <div style={{ display: "grid", gap: "6px", marginTop: "6px" }}>
                              {entry.before_state ? (
                                <div>
                                  <span style={{ fontSize: "11px", fontWeight: 600 }}>Before</span>
                                  <pre className="json-diff-box">
                                    {JSON.stringify(entry.before_state, null, 2)}
                                  </pre>
                                </div>
                              ) : null}
                              {entry.after_state ? (
                                <div>
                                  <span style={{ fontSize: "11px", fontWeight: 600 }}>After</span>
                                  <pre className="json-diff-box">
                                    {JSON.stringify(entry.after_state, null, 2)}
                                  </pre>
                                </div>
                              ) : null}
                            </div>
                          </details>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
