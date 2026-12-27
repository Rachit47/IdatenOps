import { useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { Icon } from "@/components/icons/Icon";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { EmptyState } from "@/components/ui/EmptyState";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { crmApi } from "@/lib/api/endpoints/crmApi";
import { asClientError, makeClientError } from "@/lib/api/errorMapper";
import { formatInrCompact } from "@/lib/formatters/currency";
import { formatDateTimeIst, formatOverdueAge } from "@/lib/formatters/datetime";
import { formatLabel, LEAD_STAGE_LABELS } from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import type { DuplicateCandidate, LeadStage, ProspectRecord } from "@/types/crm";

const STAGE_TONE: Record<LeadStage, BadgeTone> = {
  new: "info",
  attempted_contact: "info",
  contacted: "info",
  qualified: "agent",
  test_drive_requested: "checkedout",
  negotiation: "warning",
  won: "success",
  lost: "neutral",
  invalid: "danger",
};

const ALL_STAGES: LeadStage[] = [
  "new",
  "attempted_contact",
  "contacted",
  "qualified",
  "test_drive_requested",
  "negotiation",
  "won",
  "lost",
  "invalid",
];

export function LeadRecoveryDashboardPage(): ReactNode {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const selectedLocationId = useWorkspaceUiStore((s) => s.selectedLocationId);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const searchText = searchParams.get("q") ?? "";
  const stageFilter = (searchParams.get("stage") ?? "") as LeadStage | "";
  const bodyTypeFilter = searchParams.get("body") ?? "";
  const overdueOnly = searchParams.get("overdue") === "true";
  const selectedId = Number(searchParams.get("selected") ?? "0") || null;
  const page = Math.max(1, Number(searchParams.get("page") ?? "1") || 1);

  const [createOpen, setCreateOpen] = useState(false);
  const [prospectName, setProspectName] = useState("");
  const [prospectPhone, setProspectPhone] = useState("");
  const [prospectEmail, setProspectEmail] = useState("");
  const [prospectCity, setProspectCity] = useState("Bengaluru");
  const [leadLocationId, setLeadLocationId] = useState(String(selectedLocationId ?? 1));
  const [leadSource, setLeadSource] = useState("showroom_walk_in");
  const [preferredBody, setPreferredBody] = useState("");
  const [budgetMax, setBudgetMax] = useState("");
  const [createdProspect, setCreatedProspect] = useState<ProspectRecord | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateCandidate[]>([]);
  const [createError, setCreateError] = useState<AppClientError | null>(null);

  const updateParams = (updates: Record<string, string | null>): void => {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(updates)) {
      if (value === null || value === "") next.delete(key);
      else next.set(key, value);
    }
    setSearchParams(next, { replace: true });
  };

  const pipelineQuery = useQuery({
    queryKey: ["leads", "pipeline"],
    queryFn: () => crmApi.getPipelineSummary(),
  });

  const leadsQuery = useQuery({
    queryKey: [
      "leads",
      "list",
      { stageFilter, bodyTypeFilter, searchText, overdueOnly, selectedLocationId, page },
    ],
    queryFn: () =>
      crmApi.listLeads({
        stage: stageFilter,
        preferred_body_type: bodyTypeFilter || undefined,
        search: searchText || undefined,
        overdue_only: overdueOnly,
        location_id: selectedLocationId,
        sort_by: overdueOnly ? "next_follow_up_at" : "created_at",
        sort_dir: overdueOnly ? "asc" : "desc",
        page,
        page_size: 25,
      }),
  });

  const totalPipeline = useMemo(() => {
    const data = pipelineQuery.data;
    if (!data) return 0;
    return Object.values(data).reduce((sum, count) => sum + count, 0);
  }, [pipelineQuery.data]);

  const resetCreateForm = (): void => {
    setCreateOpen(false);
    setProspectName("");
    setProspectPhone("");
    setProspectEmail("");
    setProspectCity("Bengaluru");
    setLeadSource("showroom_walk_in");
    setPreferredBody("");
    setBudgetMax("");
    setCreatedProspect(null);
    setDuplicates([]);
    setCreateError(null);
  };

  const createLeadFlowMutation = useMutation({
    mutationFn: async (allowDuplicate: boolean) => {
      let prospect = createdProspect;
      if (!prospect) {
        prospect = await crmApi.createProspect({
          display_name: prospectName.trim(),
          phone_e164: prospectPhone.trim() || null,
          email: prospectEmail.trim() || null,
          city: prospectCity.trim(),
          contact_permission: "permitted",
          budget_max: budgetMax ? Number(budgetMax) : null,
          preferred_body_type: preferredBody || null,
        });
        setCreatedProspect(prospect);
      }

      if (!allowDuplicate) {
        const matches = await crmApi.checkDuplicates(prospect.prospect_id);
        if (matches.length > 0) {
          setDuplicates(matches);
          return null;
        }
      }

      return crmApi.createLead(
        {
          prospect_id: prospect.prospect_id,
          location_id: Number(leadLocationId) || 1,
          lead_source: leadSource,
          requested_budget_max: budgetMax ? Number(budgetMax) : null,
          requested_body_type: preferredBody || null,
        },
        allowDuplicate,
      );
    },
    onSuccess: (createdLead) => {
      if (!createdLead) return;
      setCreateError(null);
      void queryClient.invalidateQueries({ queryKey: ["leads"] });
      pushToast({
        title: "Lead created",
        description: `${createdLead.lead_code} is now in your pipeline.`,
        tone: "success",
      });
      resetCreateForm();
    },
    onError: (err) => {
      setCreateError(asClientError(err));
    },
  });

  const validateAndCreate = (allowDuplicate: boolean): void => {
    setCreateError(null);
    if (!createdProspect) {
      if (!prospectName.trim() || !prospectCity.trim()) {
        setCreateError(
          makeClientError({
            status: 422,
            code: "validation_error",
            title: "Missing required details",
            message: "Please enter both the customer name and city before continuing.",
          }),
        );
        return;
      }
      if (prospectPhone.trim() && !/^\+[1-9]\d{6,14}$/.test(prospectPhone.trim())) {
        setCreateError(
          makeClientError({
            status: 422,
            code: "invalid_phone",
            title: "Check phone format",
            message: "Use international format such as +919876543210, or leave phone blank.",
          }),
        );
        return;
      }
    }
    createLeadFlowMutation.mutate(allowDuplicate);
  };

  const handleCreateSubmit = (event: FormEvent): void => {
    event.preventDefault();
    validateAndCreate(duplicates.length > 0);
  };

  const totalItems = leadsQuery.data?.total ?? 0;
  const pageSize = leadsQuery.data?.page_size ?? 25;
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  const canWriteLeads = hasPermission("leads.write");

  return (
    <section aria-labelledby="leads-heading">
      <div className="page-header">
        <div>
          <h1 id="leads-heading">Lead Recovery</h1>
          <p>
            Track showroom inquiries, filter overdue follow-ups, and review Agent Savitar recommendations.
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn"
            onClick={() => {
              void leadsQuery.refetch();
              void pipelineQuery.refetch();
            }}
          >
            <Icon name="refresh" size={16} />
            Refresh
          </button>
          {canWriteLeads ? (
            <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
              <Icon name="plus" size={16} />
              New lead
            </button>
          ) : null}
        </div>
      </div>

      <div className="kpi-strip" aria-label="Pipeline summary">
        <div className="kpi-card">
          <span>Total leads</span>
          <strong>{pipelineQuery.isLoading ? "…" : totalPipeline}</strong>
        </div>
        <div className="kpi-card">
          <span>New</span>
          <strong>{pipelineQuery.data?.new ?? 0}</strong>
        </div>
        <div className="kpi-card">
          <span>Qualified</span>
          <strong>{pipelineQuery.data?.qualified ?? 0}</strong>
        </div>
        <div className="kpi-card">
          <span>Test drive requested</span>
          <strong>{pipelineQuery.data?.test_drive_requested ?? 0}</strong>
        </div>
        <div className="kpi-card">
          <span>Negotiation</span>
          <strong>{pipelineQuery.data?.negotiation ?? 0}</strong>
        </div>
        <div className="kpi-card">
          <span>Won</span>
          <strong>{pipelineQuery.data?.won ?? 0}</strong>
        </div>
      </div>

      <div className="filter-bar" role="search" aria-label="Filter leads">
        <label className="field" style={{ flex: "1 1 220px", gap: "2px" }}>
          <span className="visually-hidden">Search leads</span>
          <input
            className="input"
            type="search"
            placeholder="Search lead code, model, or prospect…"
            value={searchText}
            onChange={(e) => updateParams({ q: e.target.value, page: "1" })}
          />
        </label>

        <select
          className="select"
          aria-label="Filter by stage"
          style={{ width: "auto", minWidth: "180px" }}
          value={stageFilter}
          onChange={(e) => updateParams({ stage: e.target.value, page: "1" })}
        >
          <option value="">All stages</option>
          {ALL_STAGES.map((stage) => (
            <option key={stage} value={stage}>
              {formatLabel(LEAD_STAGE_LABELS, stage)}
            </option>
          ))}
        </select>

        <select
          className="select"
          aria-label="Filter by body type"
          style={{ width: "auto", minWidth: "150px" }}
          value={bodyTypeFilter}
          onChange={(e) => updateParams({ body: e.target.value, page: "1" })}
        >
          <option value="">All body types</option>
          <option value="suv">SUV</option>
          <option value="sedan">Sedan</option>
          <option value="hatchback">Hatchback</option>
          <option value="mpv">MPV</option>
          <option value="ev">EV</option>
        </select>

        <label style={{ display: "inline-flex", alignItems: "center", gap: "8px", fontSize: "14px", cursor: "pointer" }}>
          <input
            type="checkbox"
            checked={overdueOnly}
            onChange={(e) => updateParams({ overdue: e.target.checked ? "true" : null, page: "1" })}
          />
          Overdue follow-ups only
        </label>

        {searchText || stageFilter || bodyTypeFilter || overdueOnly ? (
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setSearchParams(new URLSearchParams(), { replace: true })}
          >
            Clear filters
          </button>
        ) : null}
      </div>

      {leadsQuery.isError ? (
        <ErrorBanner
          error={leadsQuery.error as unknown as AppClientError}
          onRetry={() => void leadsQuery.refetch()}
        />
      ) : null}

      <div className="table-card" style={{ marginTop: leadsQuery.isError ? "16px" : 0 }}>
        {leadsQuery.isLoading ? (
          <div style={{ padding: "16px" }}>
            <SkeletonTable rows={6} columns={6} />
          </div>
        ) : !leadsQuery.data || leadsQuery.data.items.length === 0 ? (
          <div style={{ padding: "24px" }}>
            <EmptyState
              icon="gauge"
              title="No matching leads found"
              description={
                overdueOnly
                  ? "Great news — no follow-ups are currently overdue for these filters."
                  : "Try widening your search filters or add a new showroom prospect."
              }
            />
          </div>
        ) : (
          <>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Lead</th>
                  <th>Vehicle interest</th>
                  <th>Budget</th>
                  <th>Stage</th>
                  <th>Next follow-up</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {leadsQuery.data.items.map((lead) => {
                  const isHighlighted = selectedId === lead.lead_id;
                  const overdue = formatOverdueAge(lead.next_follow_up_at_utc);
                  const interest = [lead.requested_make, lead.requested_model]
                    .filter(Boolean)
                    .join(" ");
                  const budgetRange =
                    lead.requested_budget_min || lead.requested_budget_max
                      ? `${formatInrCompact(lead.requested_budget_min)} – ${formatInrCompact(lead.requested_budget_max)}`
                      : "Not shared";
                  return (
                    <tr
                      key={lead.lead_id}
                      className={isHighlighted ? "is-highlighted" : undefined}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{lead.lead_code}</div>
                        <div style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                          Source: {formatLabel({}, lead.lead_source)} · Branch #{lead.location_id}
                        </div>
                      </td>
                      <td>
                        <div>{interest || "Open preference"}</div>
                        <div style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                          {lead.requested_body_type ? formatLabel({}, lead.requested_body_type) : "Any body type"}
                          {lead.requested_fuel_type ? ` · ${formatLabel({}, lead.requested_fuel_type)}` : ""}
                        </div>
                      </td>
                      <td style={{ fontVariantNumeric: "tabular-nums" }}>{budgetRange}</td>
                      <td>
                        <StatusBadge
                          label={formatLabel(LEAD_STAGE_LABELS, lead.stage)}
                          tone={STAGE_TONE[lead.stage]}
                        />
                      </td>
                      <td>
                        <div style={{ fontSize: "13px" }}>{formatDateTimeIst(lead.next_follow_up_at_utc)}</div>
                        {overdue.severity !== "ok" ? (
                          <StatusBadge label={overdue.label} tone="overdue" icon="clock" />
                        ) : null}
                      </td>
                      <td>
                        <Link className="btn btn-sm" to={`/workspace/leads/${lead.lead_id}`}>
                          Review
                          <Icon name="arrow-right" size={14} />
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>

            <div className="pagination-bar">
              <span>
                Showing {leadsQuery.data.items.length} of {totalItems} leads · Page {page} of {totalPages}
              </span>
              <div style={{ display: "flex", gap: "8px" }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={page <= 1}
                  onClick={() => updateParams({ page: String(page - 1) })}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={page >= totalPages}
                  onClick={() => updateParams({ page: String(page + 1) })}
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      <ConfirmDialog
        open={createOpen}
        title="Add new prospect & lead"
        description="IdatenOps checks for duplicate leads automatically before creating a new record."
        confirmLabel={duplicates.length > 0 ? "Create anyway" : "Check & create lead"}
        tone={duplicates.length > 0 ? "danger" : "primary"}
        isBusy={createLeadFlowMutation.isPending}
        onCancel={resetCreateForm}
        onConfirm={() => validateAndCreate(duplicates.length > 0)}
      >
        <form onSubmit={handleCreateSubmit} style={{ display: "grid", gap: "10px" }}>
          <ErrorBanner error={createError} />

          {duplicates.length > 0 ? (
            <div className="alert-banner alert-banner-warning" role="alert">
              <div>
                <strong>Possible duplicate lead found</strong>
                <div style={{ fontSize: "13px", marginTop: "4px" }}>
                  {duplicates.map((dup) => (
                    <div key={dup.lead_id}>
                      {dup.lead_code} ({formatLabel(LEAD_STAGE_LABELS, dup.stage)}) —{" "}
                      {formatLabel({}, dup.match_reason)}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : null}

          <label className="field">
            <span>Customer name</span>
            <input
              className="input"
              required
              value={prospectName}
              onChange={(e) => setProspectName(e.target.value)}
              disabled={Boolean(createdProspect)}
            />
          </label>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>Phone (+91…)</span>
              <input
                className="input"
                placeholder="+919876543210"
                value={prospectPhone}
                onChange={(e) => setProspectPhone(e.target.value)}
                disabled={Boolean(createdProspect)}
              />
            </label>
            <label className="field">
              <span>Email</span>
              <input
                className="input"
                type="email"
                value={prospectEmail}
                onChange={(e) => setProspectEmail(e.target.value)}
                disabled={Boolean(createdProspect)}
              />
            </label>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>City</span>
              <input
                className="input"
                required
                value={prospectCity}
                onChange={(e) => setProspectCity(e.target.value)}
                disabled={Boolean(createdProspect)}
              />
            </label>
            <label className="field">
              <span>Branch ID</span>
              <input
                className="input"
                type="number"
                min={1}
                required
                value={leadLocationId}
                onChange={(e) => setLeadLocationId(e.target.value)}
              />
            </label>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>Source</span>
              <select
                className="select"
                value={leadSource}
                onChange={(e) => setLeadSource(e.target.value)}
              >
                <option value="showroom_walk_in">Walk-in</option>
                <option value="website">Website</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="phone_call">Phone call</option>
                <option value="referral">Referral</option>
              </select>
            </label>
            <label className="field">
              <span>Body type</span>
              <select
                className="select"
                value={preferredBody}
                onChange={(e) => setPreferredBody(e.target.value)}
              >
                <option value="">Any</option>
                <option value="suv">SUV</option>
                <option value="sedan">Sedan</option>
                <option value="hatchback">Hatchback</option>
                <option value="mpv">MPV</option>
                <option value="ev">EV</option>
              </select>
            </label>
            <label className="field">
              <span>Max budget (₹)</span>
              <input
                className="input"
                type="number"
                min={0}
                value={budgetMax}
                onChange={(e) => setBudgetMax(e.target.value)}
              />
            </label>
          </div>
        </form>
      </ConfirmDialog>
    </section>
  );
}
