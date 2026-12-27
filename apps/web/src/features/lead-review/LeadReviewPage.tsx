import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Icon } from "@/components/icons/Icon";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { crmApi } from "@/lib/api/endpoints/crmApi";
import { proposalsAndAuditApi } from "@/lib/api/endpoints/proposalsAndAuditApi";
import { tasksApi } from "@/lib/api/endpoints/tasksApi";
import { apiRequest } from "@/lib/api/httpClient";
import { asClientError, makeClientError } from "@/lib/api/errorMapper";
import { formatInrCompact } from "@/lib/formatters/currency";
import { formatDateTimeIst, formatOverdueAge } from "@/lib/formatters/datetime";
import {
  formatLabel,
  LEAD_STAGE_LABELS,
  PROPOSAL_ACTION_LABELS,
  PROPOSAL_STATUS_LABELS,
  TASK_STATUS_LABELS,
} from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useSavitarStore } from "@/stores/savitarStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import {
  ALLOWED_LEAD_STAGE_TRANSITIONS,
  type LeadStage,
  type TaskStatus,
} from "@/types/crm";

interface DevInvestigationResponse {
  run_uuid: string;
  status: string;
  intent: string | null;
  proposal_status: string | null;
  proposal_reason_code: string | null;
  action_proposal_id: number | null;
  activity_count: number;
  tool_calls: number;
  model_calls: number;
  error_codes: string[];
}

export function LeadReviewPage(): ReactNode {
  const { leadId: rawLeadId } = useParams();
  const leadId = Number(rawLeadId ?? "0");
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const isHumanActor = useAuthSessionStore((s) => s.isHumanActor);
  const highlightedField = useSavitarStore((s) => s.highlightedField);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const [nextStage, setNextStage] = useState<LeadStage | "">("");
  const [stageReason, setStageReason] = useState("");
  const [assignMemberId, setAssignMemberId] = useState("");
  const [noteText, setNoteText] = useState("");
  const [proposalIdInput, setProposalIdInput] = useState(searchParams.get("proposal") ?? "");
  const [decisionNote, setDecisionNote] = useState("");
  const [pendingDecision, setPendingDecision] = useState<"approve" | "reject" | null>(null);
  const [lastInvestigation, setLastInvestigation] = useState<DevInvestigationResponse | null>(null);
  const [actionError, setActionError] = useState<AppClientError | null>(null);

  const canWriteLeads = hasPermission("leads.write");
  const canAssignLeads = hasPermission("leads.assign");
  const canWriteTasks = hasPermission("tasks.write");
  const canApproveProposals = isHumanActor() && hasPermission("proposals.approve");

  const leadQuery = useQuery({
    queryKey: ["leads", "detail", leadId],
    queryFn: () => crmApi.getLead(leadId),
    enabled: Number.isInteger(leadId) && leadId > 0,
  });

  const tasksQuery = useQuery({
    queryKey: ["tasks", "lead", leadId],
    queryFn: () => tasksApi.listTasks({ lead_id: leadId }),
    enabled: Number.isInteger(leadId) && leadId > 0,
  });

  const notesQuery = useQuery({
    queryKey: ["leads", "notes", leadId],
    queryFn: () => crmApi.listNotes(leadId),
    enabled: Number.isInteger(leadId) && leadId > 0,
  });

  const stageMutation = useMutation({
    mutationFn: () => {
      if (!nextStage) throw new Error("Choose a stage first.");
      return crmApi.transitionStage(leadId, nextStage, stageReason);
    },
    onSuccess: () => {
      setActionError(null);
      setNextStage("");
      setStageReason("");
      void queryClient.invalidateQueries({ queryKey: ["leads"] });
      pushToast({ title: "Lead stage updated", tone: "success" });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const assignMutation = useMutation({
    mutationFn: () => {
      const parsed = assignMemberId.trim() ? Number(assignMemberId.trim()) : null;
      return crmApi.assignLead(leadId, parsed);
    },
    onSuccess: () => {
      setActionError(null);
      setAssignMemberId("");
      void queryClient.invalidateQueries({ queryKey: ["leads"] });
      pushToast({ title: "Lead owner updated", tone: "success" });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const noteMutation = useMutation({
    mutationFn: () => crmApi.addNote(leadId, noteText.trim(), true),
    onSuccess: () => {
      setActionError(null);
      setNoteText("");
      void queryClient.invalidateQueries({ queryKey: ["leads", "notes", leadId] });
      pushToast({ title: "Private staff note saved", tone: "success" });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const taskMutation = useMutation({
    mutationFn: ({ taskId, status }: { taskId: number; status: TaskStatus }) =>
      tasksApi.updateTaskStatus(taskId, status),
    onSuccess: () => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["tasks", "lead", leadId] });
      pushToast({ title: "Follow-up task updated", tone: "success" });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const proposalDecisionMutation = useMutation({
    mutationFn: (mode: "approve" | "reject") => {
      const numericId = Number(proposalIdInput);
      if (!Number.isInteger(numericId) || numericId <= 0) {
        throw makeClientError({
          status: 422,
          code: "invalid_proposal_id",
          title: "Enter a valid proposal number",
          message: "Proposal ID must be a positive whole number.",
        });
      }
      return mode === "approve"
        ? proposalsAndAuditApi.approveProposal(numericId, decisionNote)
        : proposalsAndAuditApi.rejectProposal(numericId, decisionNote);
    },
    onSuccess: (result) => {
      setPendingDecision(null);
      setActionError(null);
      setDecisionNote("");
      void queryClient.invalidateQueries({ queryKey: ["leads"] });
      void queryClient.invalidateQueries({ queryKey: ["tasks", "lead", leadId] });
      pushToast({
        title: `Proposal #${result.proposal_id} ${formatLabel(PROPOSAL_STATUS_LABELS, result.proposal_status).toLowerCase()}`,
        description: `Action: ${formatLabel(PROPOSAL_ACTION_LABELS, result.action_type)}${result.replayed ? " (already processed)" : ""}.`,
        tone: result.proposal_status === "approved" ? "success" : "info",
      });
    },
    onError: (err) => {
      setPendingDecision(null);
      setActionError(asClientError(err));
      // Refresh in case of 409 stale-state conflict.
      void queryClient.invalidateQueries({ queryKey: ["leads", "detail", leadId] });
    },
  });

  // Dev-only local investigation endpoint; gracefully handles 404 in production or 503 if MCP/Ollama offline.
  const investigateMutation = useMutation({
    mutationFn: () =>
      apiRequest<DevInvestigationResponse>(`/api/lead-recovery/leads/${leadId}/investigations`, {
        method: "POST",
        body: {},
      }),
    onSuccess: (data) => {
      setActionError(null);
      setLastInvestigation(data);
      if (data.action_proposal_id) {
        setProposalIdInput(String(data.action_proposal_id));
      }
      pushToast({
        title: "Savitar investigation finished",
        description: data.action_proposal_id
          ? `Drafted proposal #${data.action_proposal_id} awaiting human review.`
          : "No proposal was created. Check trace for details.",
        tone: "info",
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  if (!Number.isInteger(leadId) || leadId <= 0) {
    return (
      <EmptyState
        icon="warning"
        title="Invalid lead link"
        description="This link does not point to a valid lead record."
        action={
          <Link className="btn btn-primary" to="/workspace/leads">
            Back to Lead Recovery
          </Link>
        }
      />
    );
  }

  if (leadQuery.isLoading) {
    return <SkeletonTable rows={6} columns={4} />;
  }

  if (leadQuery.isError || !leadQuery.data) {
    return (
      <div style={{ display: "grid", gap: "16px" }}>
        <ErrorBanner
          error={(leadQuery.error as unknown as AppClientError) ?? null}
          onRetry={() => void leadQuery.refetch()}
        />
        <Link className="btn" to="/workspace/leads">
          Back to Lead Recovery
        </Link>
      </div>
    );
  }

  const lead = leadQuery.data;
  const allowedTransitions = ALLOWED_LEAD_STAGE_TRANSITIONS[lead.stage] ?? [];
  const requiresReason = nextStage === "lost" || nextStage === "invalid";
  const overdue = formatOverdueAge(lead.next_follow_up_at_utc);

  const handleNoteSubmit = (event: FormEvent): void => {
    event.preventDefault();
    if (!noteText.trim()) return;
    noteMutation.mutate();
  };

  return (
    <section aria-labelledby="lead-review-heading">
      <div className="page-header">
        <div>
          <Link to="/workspace/leads" style={{ fontSize: "13px", color: "var(--color-text-secondary)", textDecoration: "none" }}>
            ← Back to Lead Recovery
          </Link>
          <h1 id="lead-review-heading" style={{ marginTop: "6px" }}>
            {lead.lead_code}
          </h1>
          <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap", marginTop: "4px" }}>
            <StatusBadge label={formatLabel(LEAD_STAGE_LABELS, lead.stage)} tone="info" />
            {overdue.severity !== "ok" ? (
              <StatusBadge label={overdue.label} tone="overdue" icon="clock" />
            ) : null}
            <span style={{ fontSize: "13px", color: "var(--color-text-secondary)" }}>
              Branch #{lead.location_id} · Prospect #{lead.prospect_id}
            </span>
          </div>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn"
            onClick={() => {
              void leadQuery.refetch();
              void tasksQuery.refetch();
              void notesQuery.refetch();
            }}
          >
            <Icon name="refresh" size={16} />
            Refresh
          </button>
          <button
            type="button"
            className="btn btn-agent"
            disabled={investigateMutation.isPending}
            onClick={() => investigateMutation.mutate()}
            title="Runs local Savitar investigation when MCP & Ollama are enabled"
          >
            <Icon name="command" size={16} />
            {investigateMutation.isPending ? "Investigating…" : "Run Savitar check"}
          </button>
        </div>
      </div>

      <ErrorBanner error={actionError} />

      <div className="review-split" style={{ marginTop: actionError ? "16px" : 0 }}>
        <div style={{ display: "grid", gap: "16px" }}>
          <div
            className={`surface-card${highlightedField === "evidence" ? " section-highlight" : ""}`}
            style={{ padding: "20px" }}
          >
            <h2 style={{ margin: "0 0 12px", font: "600 16px/1.3 var(--font-family-display)" }}>
              Lead Snapshot
            </h2>
            <dl className="detail-kv-grid">
              <div>
                <dt>Vehicle interest</dt>
                <dd>{[lead.requested_make, lead.requested_model].filter(Boolean).join(" ") || "Open"}</dd>
              </div>
              <div>
                <dt>Body / Fuel</dt>
                <dd>
                  {lead.requested_body_type ? formatLabel({}, lead.requested_body_type) : "Any"} ·{" "}
                  {lead.requested_fuel_type ? formatLabel({}, lead.requested_fuel_type) : "Any"}
                </dd>
              </div>
              <div>
                <dt>Budget range</dt>
                <dd>
                  {formatInrCompact(lead.requested_budget_min)} – {formatInrCompact(lead.requested_budget_max)}
                </dd>
              </div>
              <div>
                <dt>Source</dt>
                <dd>{formatLabel({}, lead.lead_source)}</dd>
              </div>
              <div>
                <dt>Assigned member</dt>
                <dd>{lead.assigned_team_member_id ? `Member #${lead.assigned_team_member_id}` : "Unassigned"}</dd>
              </div>
              <div>
                <dt>Next follow-up</dt>
                <dd>{formatDateTimeIst(lead.next_follow_up_at_utc)}</dd>
              </div>
              <div>
                <dt>Last contact</dt>
                <dd>{formatDateTimeIst(lead.last_contact_at_utc)}</dd>
              </div>
              <div>
                <dt>Purchase timeframe</dt>
                <dd>{formatLabel({}, lead.purchase_timeframe)}</dd>
              </div>
            </dl>
            {lead.closed_reason ? (
              <p style={{ margin: "12px 0 0", fontSize: "13px", color: "var(--color-text-secondary)" }}>
                Closed reason: {lead.closed_reason}
              </p>
            ) : null}
          </div>

          <div
            className={`surface-card${highlightedField === "recommendation" ? " section-highlight" : ""}`}
            style={{ padding: "20px", display: "grid", gap: "12px" }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 style={{ margin: 0, font: "600 16px/1.3 var(--font-family-display)" }}>
                Follow-up Tasks
              </h2>
              <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                Internal staff tasks only
              </span>
            </div>
            {tasksQuery.isLoading ? (
              <SkeletonTable rows={2} columns={3} />
            ) : !tasksQuery.data || tasksQuery.data.length === 0 ? (
              <p style={{ margin: 0, fontSize: "14px", color: "var(--color-text-secondary)" }}>
                No follow-up tasks linked to this lead yet.
              </p>
            ) : (
              <div style={{ display: "grid", gap: "10px" }}>
                {tasksQuery.data.map((task) => (
                  <div
                    key={task.follow_up_task_id}
                    style={{
                      border: "1px solid var(--color-border-subtle)",
                      borderRadius: "var(--radius-md)",
                      padding: "12px",
                      display: "grid",
                      gap: "6px",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "8px", flexWrap: "wrap" }}>
                      <strong>{task.title}</strong>
                      <StatusBadge
                        label={formatLabel(TASK_STATUS_LABELS, task.task_status)}
                        tone={
                          task.task_status === "completed"
                            ? "success"
                            : task.is_overdue
                              ? "overdue"
                              : "info"
                        }
                      />
                    </div>
                    <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
                      {task.task_instructions}
                    </p>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                      <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                        Due {formatDateTimeIst(task.due_at_utc)} · Priority: {formatLabel({}, task.priority)}
                      </span>
                      {canWriteTasks &&
                      (task.task_status === "open" || task.task_status === "in_progress") ? (
                        <div style={{ display: "flex", gap: "6px" }}>
                          {task.task_status === "open" ? (
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={taskMutation.isPending}
                              onClick={() =>
                                taskMutation.mutate({
                                  taskId: task.follow_up_task_id,
                                  status: "in_progress",
                                })
                              }
                            >
                              Start
                            </button>
                          ) : null}
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={taskMutation.isPending}
                            onClick={() =>
                              taskMutation.mutate({
                                taskId: task.follow_up_task_id,
                                status: "completed",
                              })
                            }
                          >
                            Mark done
                          </button>
                        </div>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="surface-card" style={{ padding: "20px", display: "grid", gap: "12px" }}>
            <h2 style={{ margin: 0, font: "600 16px/1.3 var(--font-family-display)" }}>
              Private Staff Notes
            </h2>
            {canWriteLeads ? (
              <form onSubmit={handleNoteSubmit} style={{ display: "grid", gap: "8px" }}>
                <textarea
                  className="textarea"
                  rows={3}
                  placeholder="Record showroom observations, buyer objections, or trade-in details…"
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                />
                <div style={{ display: "flex", justifyContent: "flex-end" }}>
                  <button
                    type="submit"
                    className="btn btn-primary btn-sm"
                    disabled={!noteText.trim() || noteMutation.isPending}
                  >
                    {noteMutation.isPending ? "Saving…" : "Save private note"}
                  </button>
                </div>
              </form>
            ) : null}

            {notesQuery.data && notesQuery.data.length > 0 ? (
              <div style={{ display: "grid", gap: "8px" }}>
                {notesQuery.data.map((note) => (
                  <article
                    key={note.lead_note_id}
                    style={{
                      background: "var(--color-bg-canvas)",
                      borderRadius: "var(--radius-md)",
                      padding: "10px 12px",
                    }}
                  >
                    <p style={{ margin: "0 0 6px", fontSize: "14px" }}>{note.note_text}</p>
                    <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                      {formatLabel({}, note.author_type)} · {formatDateTimeIst(note.created_at_utc)}
                      {note.is_private ? " · Staff only" : ""}
                    </span>
                  </article>
                ))}
              </div>
            ) : (
              <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
                No internal notes yet.
              </p>
            )}
          </div>
        </div>

        <aside className="sticky-drawer" aria-label="Lead decisions and approval controls">
          {lastInvestigation ? (
            <div className="surface-card" style={{ padding: "16px", display: "grid", gap: "8px" }}>
              <strong style={{ fontSize: "14px" }}>Latest Savitar Check</strong>
              <span style={{ fontSize: "13px", color: "var(--color-text-secondary)" }}>
                Status: {formatLabel({}, lastInvestigation.status)} · Tools used: {lastInvestigation.tool_calls}
              </span>
              {lastInvestigation.action_proposal_id ? (
                <span style={{ fontSize: "13px" }}>
                  Drafted proposal #{lastInvestigation.action_proposal_id}
                </span>
              ) : null}
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => navigate(`/workspace/traces/${lastInvestigation.run_uuid}`)}
              >
                <Icon name="trace" size={14} />
                Open trace
              </button>
            </div>
          ) : null}

          <div
            className={`surface-card${highlightedField === "proposal" ? " section-highlight" : ""}`}
            style={{ padding: "16px", display: "grid", gap: "10px" }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 style={{ margin: 0, font: "600 15px/1.3 var(--font-family-display)" }}>
                Human Proposal Decision
              </h2>
              <StatusBadge label="Human only" tone="warning" icon="shield-check" />
            </div>
            <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
              Approvals re-check vehicle availability, consent, and policy rules on the server before executing.
            </p>
            <label className="field">
              <span>Proposal ID</span>
              <input
                className="input"
                type="number"
                min={1}
                placeholder="e.g. 42"
                value={proposalIdInput}
                onChange={(e) => setProposalIdInput(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Decision note (optional)</span>
              <textarea
                className="textarea"
                rows={2}
                placeholder="Reason for approval or rejection…"
                value={decisionNote}
                onChange={(e) => setDecisionNote(e.target.value)}
              />
            </label>
            {canApproveProposals ? (
              <div style={{ display: "flex", gap: "8px" }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ flex: 1 }}
                  disabled={!proposalIdInput.trim() || proposalDecisionMutation.isPending}
                  onClick={() => setPendingDecision("approve")}
                >
                  Approve
                </button>
                <button
                  type="button"
                  className="btn btn-danger"
                  style={{ flex: 1 }}
                  disabled={!proposalIdInput.trim() || proposalDecisionMutation.isPending}
                  onClick={() => setPendingDecision("reject")}
                >
                  Reject
                </button>
              </div>
            ) : (
              <p style={{ margin: 0, fontSize: "12px", color: "var(--color-status-failed-fg)" }}>
                Your account cannot approve or reject AI proposals.
              </p>
            )}
          </div>

          {canWriteLeads && allowedTransitions.length > 0 ? (
            <div className="surface-card" style={{ padding: "16px", display: "grid", gap: "10px" }}>
              <h2 style={{ margin: 0, font: "600 15px/1.3 var(--font-family-display)" }}>
                Update Stage
              </h2>
              <select
                className="select"
                aria-label="Choose next lead stage"
                value={nextStage}
                onChange={(e) => setNextStage(e.target.value as LeadStage | "")}
              >
                <option value="">Select next stage…</option>
                {allowedTransitions.map((stage) => (
                  <option key={stage} value={stage}>
                    {formatLabel(LEAD_STAGE_LABELS, stage)}
                  </option>
                ))}
              </select>
              <input
                className="input"
                placeholder={requiresReason ? "Reason required for closing…" : "Optional reason…"}
                value={stageReason}
                onChange={(e) => setStageReason(e.target.value)}
              />
              <button
                type="button"
                className="btn btn-primary"
                disabled={
                  !nextStage ||
                  (requiresReason && !stageReason.trim()) ||
                  stageMutation.isPending
                }
                onClick={() => stageMutation.mutate()}
              >
                {stageMutation.isPending ? "Updating…" : "Save stage"}
              </button>
            </div>
          ) : null}

          {canAssignLeads ? (
            <div className="surface-card" style={{ padding: "16px", display: "grid", gap: "10px" }}>
              <h2 style={{ margin: 0, font: "600 15px/1.3 var(--font-family-display)" }}>
                Assign Team Member
              </h2>
              <input
                className="input"
                type="number"
                min={1}
                placeholder="Team member ID (blank to unassign)"
                value={assignMemberId}
                onChange={(e) => setAssignMemberId(e.target.value)}
              />
              <button
                type="button"
                className="btn"
                disabled={assignMutation.isPending}
                onClick={() => assignMutation.mutate()}
              >
                {assignMutation.isPending ? "Assigning…" : "Update owner"}
              </button>
            </div>
          ) : null}
        </aside>
      </div>

      <ConfirmDialog
        open={pendingDecision !== null}
        title={
          pendingDecision === "approve"
            ? `Approve proposal #${proposalIdInput}?`
            : `Reject proposal #${proposalIdInput}?`
        }
        description={
          pendingDecision === "approve"
            ? "The server will re-validate policy, consent, and availability right now before running this action."
            : "The proposal will be marked rejected and no business change will execute."
        }
        confirmLabel={pendingDecision === "approve" ? "Confirm approval" : "Confirm rejection"}
        tone={pendingDecision === "approve" ? "primary" : "danger"}
        isBusy={proposalDecisionMutation.isPending}
        onCancel={() => setPendingDecision(null)}
        onConfirm={() => {
          if (pendingDecision) proposalDecisionMutation.mutate(pendingDecision);
        }}
      />
    </section>
  );
}
