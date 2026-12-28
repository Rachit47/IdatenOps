import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { KeyValueList } from "@/components/ui/ReadableDataView";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { ownerAndGovernanceApi } from "@/lib/api/endpoints/ownerAndGovernanceApi";
import { asClientError } from "@/lib/api/errorMapper";
import {
  formatLabel,
  WORKFLOW_CONTROL_STATE_LABELS,
} from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import {
  AUTONOMY_LEVEL_LABELS,
  type AutonomyLevel,
  type WorkflowControlRecord,
  type WorkflowControlState,
} from "@/types/governance";

function pct(rate: number | undefined): string {
  if (rate === undefined || !Number.isFinite(rate)) return "—";
  return `${(rate * 100).toFixed(1)}%`;
}

const CONTROL_TONE: Record<WorkflowControlState, BadgeTone> = {
  active: "success",
  paused: "warning",
  restricted: "danger",
};

export function OwnerCommandCentrePage(): ReactNode {
  const queryClient = useQueryClient();
  const actor = useAuthSessionStore((s) => s.actor);
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const isHumanActor = useAuthSessionStore((s) => s.isHumanActor);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const canDashboard = hasPermission("owner.dashboard");
  const canGovern = hasPermission("ai.govern");
  const canToggleKillSwitch = isHumanActor() && canGovern;
  const isPlatformAdmin = actor?.identity_type === "platform_admin";

  const [editingControl, setEditingControl] = useState<WorkflowControlRecord | null>(null);
  const [nextState, setNextState] = useState<WorkflowControlState>("paused");
  const [nextLevel, setNextLevel] = useState<AutonomyLevel>(2);
  const [reasonNote, setReasonNote] = useState("");
  const [actionError, setActionError] = useState<AppClientError | null>(null);

  const dashboardQuery = useQuery({
    queryKey: ["owner", "dashboard"],
    queryFn: () => ownerAndGovernanceApi.getOwnerDashboard(),
    enabled: canDashboard,
  });

  const workflowsQuery = useQuery({
    queryKey: ["owner", "workflows"],
    queryFn: () => ownerAndGovernanceApi.listWorkflowControls(),
    enabled: canGovern,
  });

  // Strict security guard: only platform admins query global observability telemetry.
  const metricsQuery = useQuery({
    queryKey: ["observability", "metrics"],
    queryFn: () => ownerAndGovernanceApi.getPlatformMetrics(),
    enabled: isPlatformAdmin,
  });

  const updateControlMutation = useMutation({
    mutationFn: () => {
      if (!editingControl) throw new Error("No workflow selected.");
      return ownerAndGovernanceApi.updateWorkflowControl(editingControl.workflow_code, {
        autonomy_level: nextLevel,
        control_state: nextState,
        reason_note: reasonNote,
      });
    },
    onSuccess: (updated) => {
      setEditingControl(null);
      setReasonNote("");
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["owner"] });
      pushToast({
        title: `${updated.title} set to ${formatLabel(WORKFLOW_CONTROL_STATE_LABELS, updated.control_state)}`,
        description: AUTONOMY_LEVEL_LABELS[updated.autonomy_level],
        tone: updated.control_state === "active" ? "success" : "warning",
      });
    },
    onError: (err) => {
      setEditingControl(null);
      setActionError(asClientError(err));
    },
  });

  const openControlModal = (ctrl: WorkflowControlRecord): void => {
    setEditingControl(ctrl);
    setNextState(ctrl.control_state);
    setNextLevel(ctrl.autonomy_level);
    setReasonNote(ctrl.reason_note ?? "");
    setActionError(null);
  };

  if (!canDashboard && !canGovern) {
    return (
      <EmptyState
        icon="lock"
        title="Owner Command Centre restricted"
        description="This screen requires owner dashboard or AI governance permissions."
      />
    );
  }

  const reports = dashboardQuery.data?.reports;
  const controls = workflowsQuery.data ?? dashboardQuery.data?.automation_controls ?? [];

  return (
    <section aria-labelledby="owner-heading">
      <div className="page-header">
        <div>
          <h1 id="owner-heading">Owner Command Centre</h1>
          <p>
            Deterministic SQL business metrics paired with human-only kill switches for all AI-operated workflows.
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn"
            onClick={() => {
              if (canDashboard) void dashboardQuery.refetch();
              if (canGovern) void workflowsQuery.refetch();
              if (isPlatformAdmin) void metricsQuery.refetch();
            }}
          >
            <Icon name="refresh" size={16} />
            Refresh
          </button>
        </div>
      </div>

      <ErrorBanner error={actionError} />
      {dashboardQuery.isError ? (
        <div style={{ marginTop: "12px" }}>
          <ErrorBanner
            error={asClientError(dashboardQuery.error)}
            onRetry={() => void dashboardQuery.refetch()}
          />
        </div>
      ) : null}

      {dashboardQuery.isLoading ? (
        <div className="surface-card" style={{ padding: "16px", marginTop: "12px" }}>
          <SkeletonTable rows={4} columns={4} />
        </div>
      ) : reports ? (
        <>
          <div className="kpi-strip" style={{ marginTop: "16px" }}>
            <div className="kpi-card">
              <span>Lead conversion</span>
              <strong>{pct(reports.lead_conversion_rate)}</strong>
            </div>
            <div className="kpi-card">
              <span>Overdue leads</span>
              <strong>{reports.overdue_leads}</strong>
            </div>
            <div className="kpi-card">
              <span>Follow-up completion</span>
              <strong>{pct(reports.follow_up_completion_rate)}</strong>
            </div>
            <div className="kpi-card">
              <span>Test drive completion</span>
              <strong>{pct(reports.test_drive_completion_rate)}</strong>
            </div>
            <div className="kpi-card">
              <span>Vehicle turnover</span>
              <strong>{pct(reports.vehicle_turnover_rate)}</strong>
            </div>
            <div className="kpi-card">
              <span>Pending approvals</span>
              <strong>{reports.pending_proposals}</strong>
            </div>
          </div>

          {dashboardQuery.data && dashboardQuery.data.alerts.length > 0 ? (
            <div style={{ display: "grid", gap: "8px", marginBottom: "16px" }}>
              {dashboardQuery.data.alerts.map((alert) => (
                <div
                  key={alert.alert_code}
                  className={`alert-banner ${
                    alert.severity === "critical"
                      ? "alert-banner-error"
                      : alert.severity === "warning"
                        ? "alert-banner-warning"
                        : "alert-banner-info"
                  }`}
                >
                  <span>
                    <strong>{alert.count}</strong> · {alert.message}
                  </span>
                </div>
              ))}
            </div>
          ) : null}

          <div className="review-split" style={{ marginBottom: "20px" }}>
            <div className="table-card">
              <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--color-border-subtle)" }}>
                <strong style={{ fontSize: "15px" }}>Team Performance</strong>
              </div>
              {reports.staff_performance.length === 0 ? (
                <div style={{ padding: "18px 20px", fontSize: "14px", color: "var(--color-text-secondary)" }}>
                  No staff activity recorded yet.
                </div>
              ) : (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Staff member</th>
                      <th>Leads assigned</th>
                      <th>Won</th>
                      <th>Tasks done</th>
                      <th>Drives done</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reports.staff_performance.map((row) => (
                      <tr key={row.team_member_id}>
                        <td style={{ fontWeight: 500 }}>{row.display_name}</td>
                        <td>{row.leads_assigned}</td>
                        <td>{row.leads_won}</td>
                        <td>{row.tasks_completed}</td>
                        <td>{row.test_drives_completed}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="surface-card" style={{ padding: "18px", display: "grid", gap: "12px" }}>
              <strong style={{ fontSize: "15px" }}>Inventory Stock & Ageing</strong>
              <dl className="detail-kv-grid">
                <div>
                  <dt>Available</dt>
                  <dd>{reports.stock_available}</dd>
                </div>
                <div>
                  <dt>Reserved</dt>
                  <dd>{reports.stock_reserved}</dd>
                </div>
                <div>
                  <dt>Sold</dt>
                  <dd>{reports.stock_sold}</dd>
                </div>
                <div>
                  <dt>Withdrawn</dt>
                  <dd>{reports.stock_withdrawn}</dd>
                </div>
                <div>
                  <dt>0–30 days</dt>
                  <dd>{reports.inventory_ageing.days_0_to_30}</dd>
                </div>
                <div>
                  <dt>31–60 days</dt>
                  <dd>{reports.inventory_ageing.days_31_to_60}</dd>
                </div>
                <div>
                  <dt>61–90 days</dt>
                  <dd>{reports.inventory_ageing.days_61_to_90}</dd>
                </div>
                <div>
                  <dt>Over 90 days</dt>
                  <dd>{reports.inventory_ageing.days_over_90}</dd>
                </div>
              </dl>
            </div>
          </div>
        </>
      ) : null}

      <div className="table-card">
        <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--color-border-subtle)", display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
          <strong style={{ fontSize: "15px" }}>AI Workflow Kill Switches & Autonomy Controls</strong>
          <StatusBadge label="Human owner only" tone="warning" icon="shield-check" />
        </div>
        {controls.length === 0 ? (
          <div style={{ padding: "20px", fontSize: "14px", color: "var(--color-text-secondary)" }}>
            No workflow controls loaded.
          </div>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Workflow</th>
                <th>Autonomy Level</th>
                <th>State</th>
                <th>Control</th>
              </tr>
            </thead>
            <tbody>
              {controls.map((ctrl) => (
                <tr key={ctrl.workflow_code}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{ctrl.title}</div>
                    {ctrl.reason_note ? (
                      <div style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                        Note: {ctrl.reason_note}
                      </div>
                    ) : null}
                    {ctrl.non_overridable_restricted ? (
                      <div style={{ marginTop: "4px" }}>
                        <StatusBadge label="Platform safety floor" tone="danger" icon="lock" />
                      </div>
                    ) : null}
                  </td>
                  <td style={{ fontSize: "13px" }}>
                    {AUTONOMY_LEVEL_LABELS[ctrl.autonomy_level]}
                  </td>
                  <td>
                    <StatusBadge
                      label={formatLabel(WORKFLOW_CONTROL_STATE_LABELS, ctrl.control_state)}
                      tone={CONTROL_TONE[ctrl.control_state]}
                    />
                  </td>
                  <td>
                    {canToggleKillSwitch ? (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => openControlModal(ctrl)}
                      >
                        <Icon name="kill-switch" size={14} />
                        Configure
                      </button>
                    ) : (
                      <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                        View only
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {isPlatformAdmin ? (
        <div className="surface-card" style={{ padding: "18px", marginTop: "20px", display: "grid", gap: "8px" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: "15px" }}>Platform Runtime Telemetry (Admin only)</strong>
            <StatusBadge label="Global metrics" tone="agent" />
          </div>
          {metricsQuery.data ? (
            <KeyValueList data={metricsQuery.data} emptyLabel="No runtime telemetry recorded yet." />
          ) : (
            <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
              Loading platform telemetry…
            </p>
          )}
        </div>
      ) : null}

      <ConfirmDialog
        open={editingControl !== null}
        title={editingControl ? `Update "${editingControl.title}"` : "Update workflow"}
        description="Pausing or restricting a workflow takes effect immediately for Agent Savitar."
        tone={nextState === "active" ? "primary" : "danger"}
        confirmLabel="Apply control change"
        isBusy={updateControlMutation.isPending}
        onCancel={() => setEditingControl(null)}
        onConfirm={() => updateControlMutation.mutate()}
      >
        <label className="field">
          <span>Control state</span>
          <select
            className="select"
            value={nextState}
            onChange={(e) => setNextState(e.target.value as WorkflowControlState)}
          >
            <option value="active">Active</option>
            <option value="paused">Paused (kill switch)</option>
            <option value="restricted">Restricted</option>
          </select>
        </label>
        <label className="field">
          <span>Autonomy level</span>
          <select
            className="select"
            value={nextLevel}
            onChange={(e) => setNextLevel(Number(e.target.value) as AutonomyLevel)}
          >
            <option value={1} disabled={Boolean(editingControl?.non_overridable_restricted)}>
              Level 1 — Autonomous (bounded)
            </option>
            <option value={2} disabled={Boolean(editingControl?.non_overridable_restricted)}>
              Level 2 — Human approval required
            </option>
            <option value={3}>Level 3 — Restricted (blocked)</option>
          </select>
        </label>
        <label className="field">
          <span>Reason note (optional)</span>
          <input
            className="input"
            placeholder="e.g. Pausing outbound messages during holiday hours"
            value={reasonNote}
            onChange={(e) => setReasonNote(e.target.value)}
          />
        </label>
      </ConfirmDialog>
    </section>
  );
}
