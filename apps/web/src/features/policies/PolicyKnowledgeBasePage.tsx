import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { commsAndPoliciesApi } from "@/lib/api/endpoints/commsAndPoliciesApi";
import { asClientError } from "@/lib/api/errorMapper";
import { formatDateIst, formatDateTimeIst } from "@/lib/formatters/datetime";
import {
  formatLabel,
  POLICY_AUDIENCE_LABELS,
  POLICY_STATUS_LABELS,
} from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import {
  ALLOWED_POLICY_TRANSITIONS,
  type PolicyAudience,
  type PolicyStatus,
  type PolicyVersionRecord,
} from "@/types/operations";

const POLICY_TONE: Record<PolicyStatus, BadgeTone> = {
  draft: "warning",
  approved: "success",
  rejected: "danger",
  archived: "neutral",
};

const AUDIENCE_TONE: Record<PolicyAudience, BadgeTone> = {
  internal: "checkedout",
  customer_public: "success",
  both: "info",
};

export function PolicyKnowledgeBasePage(): ReactNode {
  const queryClient = useQueryClient();
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const isHumanActor = useAuthSessionStore((s) => s.isHumanActor);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const canManage = isHumanActor() && hasPermission("policies.manage");
  const canViewIngestions = hasPermission("policies.manage");

  const [documentCode, setDocumentCode] = useState("");
  const [statusFilter, setStatusFilter] = useState<PolicyStatus | "">("");
  const [audienceFilter, setAudienceFilter] = useState<PolicyAudience | "">("");
  const [pendingTransition, setPendingTransition] = useState<{
    policy: PolicyVersionRecord;
    nextStatus: PolicyStatus;
  } | null>(null);
  const [actionError, setActionError] = useState<AppClientError | null>(null);

  const versionsQuery = useQuery({
    queryKey: ["policies", "versions", { documentCode, statusFilter, audienceFilter }],
    queryFn: () =>
      commsAndPoliciesApi.listPolicyVersions({
        document_code: documentCode.trim() || undefined,
        policy_status: statusFilter,
        audience: audienceFilter,
      }),
  });

  const failedIngestionsQuery = useQuery({
    queryKey: ["policies", "failed-ingestions"],
    queryFn: () => commsAndPoliciesApi.listFailedIngestions(),
    enabled: canViewIngestions,
  });

  const transitionMutation = useMutation({
    mutationFn: ({ policyId, status }: { policyId: number; status: PolicyStatus }) =>
      commsAndPoliciesApi.updatePolicyStatus(policyId, status),
    onSuccess: (updated) => {
      setPendingTransition(null);
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["policies"] });
      pushToast({
        title: `${updated.title} (${updated.version_label}) marked ${formatLabel(POLICY_STATUS_LABELS, updated.status)}`,
        tone: updated.status === "approved" ? "success" : "info",
      });
    },
    onError: (err) => {
      setPendingTransition(null);
      setActionError(asClientError(err));
      void queryClient.invalidateQueries({ queryKey: ["policies"] });
    },
  });

  return (
    <section aria-labelledby="policies-heading">
      <div className="page-header">
        <div>
          <h1 id="policies-heading">Policy Knowledge Base</h1>
          <p>
            Review dealership policy versions, audience visibility, and approval status. MySQL remains the authoritative policy source.
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn"
            onClick={() => {
              void versionsQuery.refetch();
              if (canViewIngestions) void failedIngestionsQuery.refetch();
            }}
          >
            <Icon name="refresh" size={16} />
            Refresh
          </button>
        </div>
      </div>

      <div className="filter-bar" role="search" aria-label="Filter policies">
        <input
          className="input"
          style={{ width: "220px" }}
          placeholder="Document code…"
          aria-label="Filter by document code"
          value={documentCode}
          onChange={(e) => setDocumentCode(e.target.value)}
        />
        <select
          className="select"
          style={{ width: "auto", minWidth: "160px" }}
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as PolicyStatus | "")}
        >
          <option value="">All statuses</option>
          <option value="draft">Draft</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
          <option value="archived">Archived</option>
        </select>
        <select
          className="select"
          style={{ width: "auto", minWidth: "160px" }}
          aria-label="Filter by audience"
          value={audienceFilter}
          onChange={(e) => setAudienceFilter(e.target.value as PolicyAudience | "")}
        >
          <option value="">All audiences</option>
          <option value="internal">Staff only</option>
          <option value="customer_public">Public buyers</option>
          <option value="both">Staff & buyers</option>
        </select>
      </div>

      <ErrorBanner error={actionError} />

      <div className="table-card" style={{ marginTop: actionError ? "16px" : 0 }}>
        {versionsQuery.isError ? (
          <div style={{ padding: "16px" }}>
            <ErrorBanner
              error={asClientError(versionsQuery.error)}
              onRetry={() => void versionsQuery.refetch()}
            />
          </div>
        ) : versionsQuery.isLoading ? (
          <div style={{ padding: "16px" }}>
            <SkeletonTable rows={5} columns={5} />
          </div>
        ) : !versionsQuery.data || versionsQuery.data.length === 0 ? (
          <div style={{ padding: "24px" }}>
            <EmptyState
              icon="policy"
              title="No policy versions found"
              description="Adjust your filters to see other policy revisions."
            />
          </div>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Policy & Version</th>
                <th>Audience</th>
                <th>Effective Window</th>
                <th>Status</th>
                <th>Governance</th>
              </tr>
            </thead>
            <tbody>
              {versionsQuery.data.map((policy) => {
                const transitions = ALLOWED_POLICY_TRANSITIONS[policy.status] ?? [];
                return (
                  <tr key={policy.policy_document_id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{policy.title}</div>
                      <div style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                        <span className="mono">{policy.document_code}</span> · {policy.version_label} · {policy.chunk_count} indexed chunks
                      </div>
                    </td>
                    <td>
                      <StatusBadge
                        label={formatLabel(POLICY_AUDIENCE_LABELS, policy.audience)}
                        tone={AUDIENCE_TONE[policy.audience]}
                      />
                    </td>
                    <td style={{ fontSize: "13px" }}>
                      {policy.effective_from || policy.effective_to
                        ? `${formatDateIst(policy.effective_from)} → ${formatDateIst(policy.effective_to)}`
                        : "Open-ended"}
                      {policy.is_effective_today ? (
                        <div style={{ marginTop: "2px" }}>
                          <StatusBadge label="Effective today" tone="success" />
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <StatusBadge
                        label={formatLabel(POLICY_STATUS_LABELS, policy.status)}
                        tone={POLICY_TONE[policy.status]}
                      />
                    </td>
                    <td>
                      {canManage && transitions.length > 0 ? (
                        <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                          {transitions.map((nextStatus) => (
                            <button
                              key={nextStatus}
                              type="button"
                              className={
                                nextStatus === "approved"
                                  ? "btn btn-sm btn-primary"
                                  : nextStatus === "rejected"
                                    ? "btn btn-sm btn-danger"
                                    : "btn btn-sm"
                              }
                              onClick={() => setPendingTransition({ policy, nextStatus })}
                            >
                              {nextStatus === "approved"
                                ? "Approve"
                                : nextStatus === "rejected"
                                  ? "Reject"
                                  : nextStatus === "archived"
                                    ? "Archive"
                                    : "Move to Draft"}
                            </button>
                          ))}
                        </div>
                      ) : (
                        <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                          {transitions.length === 0 ? "Locked" : "Human manager required"}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {canViewIngestions ? (
        <div className="table-card" style={{ marginTop: "20px" }}>
          <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--color-border-subtle)", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: "15px" }}>Failed Policy Ingestion Jobs</strong>
            <StatusBadge
              label={`${failedIngestionsQuery.data?.length ?? 0} failed`}
              tone={(failedIngestionsQuery.data?.length ?? 0) > 0 ? "danger" : "success"}
            />
          </div>
          {!failedIngestionsQuery.data || failedIngestionsQuery.data.length === 0 ? (
            <div style={{ padding: "18px 20px", fontSize: "14px", color: "var(--color-text-secondary)" }}>
              No failed document ingestion jobs.
            </div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Filename</th>
                  <th>Error</th>
                  <th>Retries</th>
                  <th>Updated (IST)</th>
                </tr>
              </thead>
              <tbody>
                {failedIngestionsQuery.data.map((job) => (
                  <tr key={job.job_id}>
                    <td className="mono" style={{ fontSize: "13px" }}>{job.filename}</td>
                    <td>{job.error_code ? formatLabel({}, job.error_code) : "Unknown error"}</td>
                    <td>{job.retry_count}</td>
                    <td style={{ fontSize: "13px", whiteSpace: "nowrap" }}>
                      {formatDateTimeIst(job.updated_at_utc)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : null}

      <ConfirmDialog
        open={pendingTransition !== null}
        title={
          pendingTransition
            ? `Change "${pendingTransition.policy.title}" to ${formatLabel(POLICY_STATUS_LABELS, pendingTransition.nextStatus)}?`
            : "Update policy status"
        }
        description="Policy approval changes affect what Agent Savitar is allowed to cite during proposal checks."
        tone={pendingTransition?.nextStatus === "rejected" ? "danger" : "primary"}
        confirmLabel="Confirm status change"
        isBusy={transitionMutation.isPending}
        onCancel={() => setPendingTransition(null)}
        onConfirm={() => {
          if (!pendingTransition) return;
          transitionMutation.mutate({
            policyId: pendingTransition.policy.policy_document_id,
            status: pendingTransition.nextStatus,
          });
        }}
      />
    </section>
  );
}
