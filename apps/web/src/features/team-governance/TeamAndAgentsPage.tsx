import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ownerAndGovernanceApi } from "@/lib/api/endpoints/ownerAndGovernanceApi";
import { asClientError, makeClientError } from "@/lib/api/errorMapper";
import {
  formatLabel,
  IDENTITY_TYPE_LABELS,
  PERMISSION_LABELS,
} from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import type { InvitationCreateResponse } from "@/types/governance";

const ASSIGNABLE_PERMISSIONS = [
  "leads.read",
  "leads.write",
  "leads.assign",
  "inventory.read",
  "inventory.write",
  "tasks.read",
  "tasks.write",
  "bookings.read",
  "bookings.write",
  "bookings.lifecycle",
  "proposals.read",
  "proposals.approve",
  "comms.read",
  "comms.send",
  "policies.read",
  "policies.manage",
  "reports.read",
  "ai.invoke",
  "ai.memory.read",
  "ai.memory.write",
  "audit.read",
];

export function TeamAndAgentsPage(): ReactNode {
  const queryClient = useQueryClient();
  const actor = useAuthSessionStore((s) => s.actor);
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const isHumanActor = useAuthSessionStore((s) => s.isHumanActor);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const canReadLocations = hasPermission("locations.read");
  const canManageLocations = isHumanActor() && hasPermission("locations.manage");
  const canManageTeams = isHumanActor() && hasPermission("teams.manage");
  const canManageUsers = isHumanActor() && hasPermission("users.manage");

  const [actionError, setActionError] = useState<AppClientError | null>(null);

  // Branch & Team creation
  const [locCode, setLocCode] = useState("");
  const [locName, setLocName] = useState("");
  const [locCity, setLocCity] = useState("");
  const [locState, setLocState] = useState("");

  const [teamCode, setTeamCode] = useState("");
  const [teamName, setTeamName] = useState("");
  const [teamLocId, setTeamLocId] = useState("");

  // Invite form
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"dealership_admin" | "dealership_owner" | "customer">("dealership_admin");
  const [selectedPermissions, setSelectedPermissions] = useState<string[]>([
    "leads.read",
    "tasks.read",
    "inventory.read",
  ]);
  const [lastInviteResult, setLastInviteResult] = useState<InvitationCreateResponse | null>(null);

  // User active status toggle
  const [statusUserId, setStatusUserId] = useState("");
  const [pendingStatusToggle, setPendingStatusToggle] = useState<{
    userId: number;
    isActive: boolean;
  } | null>(null);

  const profileQuery = useQuery({
    queryKey: ["dealership", "profile"],
    queryFn: () => ownerAndGovernanceApi.getDealershipProfile(),
    enabled: canReadLocations,
  });

  const locationsQuery = useQuery({
    queryKey: ["dealership", "locations"],
    queryFn: () => ownerAndGovernanceApi.listLocations(),
    enabled: canReadLocations,
  });

  const teamsQuery = useQuery({
    queryKey: ["dealership", "teams"],
    queryFn: () => ownerAndGovernanceApi.listTeams(),
    enabled: canReadLocations,
  });

  const createLocationMutation = useMutation({
    mutationFn: () =>
      ownerAndGovernanceApi.createLocation({
        location_code: locCode.trim().toUpperCase(),
        location_name: locName.trim(),
        city: locCity.trim(),
        state: locState.trim(),
      }),
    onSuccess: () => {
      setLocCode("");
      setLocName("");
      setLocCity("");
      setLocState("");
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["dealership", "locations"] });
      pushToast({ title: "Branch added", tone: "success" });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const createTeamMutation = useMutation({
    mutationFn: () =>
      ownerAndGovernanceApi.createTeam({
        team_code: teamCode.trim().toUpperCase(),
        display_name: teamName.trim(),
        location_id: teamLocId ? Number(teamLocId) : null,
      }),
    onSuccess: () => {
      setTeamCode("");
      setTeamName("");
      setTeamLocId("");
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["dealership", "teams"] });
      pushToast({ title: "Team created", tone: "success" });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const inviteMutation = useMutation({
    mutationFn: () =>
      ownerAndGovernanceApi.createInvitation({
        email: inviteEmail.trim(),
        identity_type: inviteRole,
        permission_codes: inviteRole === "customer" ? [] : selectedPermissions,
      }),
    onSuccess: (result) => {
      setLastInviteResult(result);
      setInviteEmail("");
      setActionError(null);
      pushToast({
        title: "Invitation created",
        description:
          result.invitation_token === null
            ? "Token withheld in production — deliver via your out-of-band channel."
            : "Local development token generated below.",
        tone: "success",
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const statusMutation = useMutation({
    mutationFn: ({ userId, isActive }: { userId: number; isActive: boolean }) =>
      ownerAndGovernanceApi.setUserActiveStatus(userId, isActive),
    onSuccess: (_, vars) => {
      setPendingStatusToggle(null);
      setStatusUserId("");
      setActionError(null);
      pushToast({
        title: `User #${vars.userId} ${vars.isActive ? "activated" : "deactivated"}`,
        description: vars.isActive
          ? "Account can sign in again."
          : "All active sessions have been revoked.",
        tone: vars.isActive ? "success" : "warning",
      });
    },
    onError: (err) => {
      setPendingStatusToggle(null);
      setActionError(asClientError(err));
    },
  });

  const togglePermission = (code: string): void => {
    setSelectedPermissions((prev) =>
      prev.includes(code) ? prev.filter((item) => item !== code) : [...prev, code],
    );
  };

  const handleInviteSubmit = (event: FormEvent): void => {
    event.preventDefault();
    if (!inviteEmail.trim()) {
      setActionError(
        makeClientError({
          status: 422,
          code: "validation_error",
          title: "Email required",
          message: "Enter the recipient's email address.",
        }),
      );
      return;
    }
    inviteMutation.mutate();
  };

  const parsedStatusUserId = Number(statusUserId);
  const validStatusUserId =
    Number.isInteger(parsedStatusUserId) && parsedStatusUserId > 0
      ? parsedStatusUserId
      : null;

  return (
    <section aria-labelledby="team-heading">
      <div className="page-header">
        <div>
          <h1 id="team-heading">Team, Branches & AI Identities</h1>
          <p>
            Manage showroom branches, teams, staff invitations, and account status. Platform-level permissions remain human-admin only.
          </p>
        </div>
        {profileQuery.data ? (
          <StatusBadge
            label={`${profileQuery.data.display_name} · ${profileQuery.data.tenant_code}`}
            tone="info"
          />
        ) : null}
      </div>

      <ErrorBanner error={actionError} />

      <div className="review-split" style={{ marginTop: actionError ? "16px" : 0 }}>
        <div style={{ display: "grid", gap: "16px" }}>
          <div className="table-card">
            <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--color-border-subtle)" }}>
              <strong style={{ fontSize: "15px" }}>Showroom Branches</strong>
            </div>
            {locationsQuery.data && locationsQuery.data.length > 0 ? (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Branch</th>
                    <th>City / State</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {locationsQuery.data.map((loc) => (
                    <tr key={loc.location_id}>
                      <td className="mono">{loc.location_code}</td>
                      <td style={{ fontWeight: 500 }}>{loc.location_name}</td>
                      <td>
                        {loc.city}, {loc.state}
                      </td>
                      <td>
                        <StatusBadge
                          label={loc.is_active ? "Active" : "Inactive"}
                          tone={loc.is_active ? "success" : "neutral"}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div style={{ padding: "18px 20px", fontSize: "14px", color: "var(--color-text-secondary)" }}>
                No branches configured yet.
              </div>
            )}

            {canManageLocations ? (
              <form
                style={{ padding: "14px 16px", borderTop: "1px solid var(--color-border-subtle)", display: "grid", gap: "8px", gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))" }}
                onSubmit={(e) => {
                  e.preventDefault();
                  createLocationMutation.mutate();
                }}
              >
                <input className="input mono" placeholder="BLR-01" value={locCode} onChange={(e) => setLocCode(e.target.value)} required />
                <input className="input" placeholder="Branch name" value={locName} onChange={(e) => setLocName(e.target.value)} required />
                <input className="input" placeholder="City" value={locCity} onChange={(e) => setLocCity(e.target.value)} required />
                <input className="input" placeholder="State" value={locState} onChange={(e) => setLocState(e.target.value)} required />
                <button type="submit" className="btn btn-primary" disabled={createLocationMutation.isPending}>
                  Add branch
                </button>
              </form>
            ) : null}
          </div>

          <div className="table-card">
            <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--color-border-subtle)" }}>
              <strong style={{ fontSize: "15px" }}>Teams</strong>
            </div>
            {teamsQuery.data && teamsQuery.data.length > 0 ? (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Team</th>
                    <th>Branch</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {teamsQuery.data.map((team) => (
                    <tr key={team.team_id}>
                      <td className="mono">{team.team_code}</td>
                      <td style={{ fontWeight: 500 }}>{team.display_name}</td>
                      <td>{team.location_id ? `Branch #${team.location_id}` : "All branches"}</td>
                      <td>
                        <StatusBadge
                          label={team.is_active ? "Active" : "Inactive"}
                          tone={team.is_active ? "success" : "neutral"}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div style={{ padding: "18px 20px", fontSize: "14px", color: "var(--color-text-secondary)" }}>
                No teams created yet.
              </div>
            )}

            {canManageTeams ? (
              <form
                style={{ padding: "14px 16px", borderTop: "1px solid var(--color-border-subtle)", display: "grid", gap: "8px", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))" }}
                onSubmit={(e) => {
                  e.preventDefault();
                  createTeamMutation.mutate();
                }}
              >
                <input className="input mono" placeholder="SALES-A" value={teamCode} onChange={(e) => setTeamCode(e.target.value)} required />
                <input className="input" placeholder="Team display name" value={teamName} onChange={(e) => setTeamName(e.target.value)} required />
                <input className="input" type="number" min={1} placeholder="Branch ID (optional)" value={teamLocId} onChange={(e) => setTeamLocId(e.target.value)} />
                <button type="submit" className="btn btn-primary" disabled={createTeamMutation.isPending}>
                  Add team
                </button>
              </form>
            ) : null}
          </div>

          <div className="surface-card" style={{ padding: "18px", display: "grid", gap: "10px" }}>
            <strong style={{ fontSize: "15px" }}>Account Activation Control</strong>
            <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
              Deactivating a staff account immediately revokes all active sessions. Full user directory listing is not yet exposed on <span className="mono">/api/v1/*</span>.
            </p>
            {canManageUsers ? (
              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
                <input
                  className="input"
                  style={{ width: "180px" }}
                  type="number"
                  min={1}
                  placeholder="User ID"
                  value={statusUserId}
                  onChange={(e) => setStatusUserId(e.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={!validStatusUserId}
                  onClick={() => validStatusUserId && setPendingStatusToggle({ userId: validStatusUserId, isActive: true })}
                >
                  Activate
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  disabled={!validStatusUserId || validStatusUserId === actor?.user_id}
                  onClick={() => validStatusUserId && setPendingStatusToggle({ userId: validStatusUserId, isActive: false })}
                >
                  Deactivate
                </button>
              </div>
            ) : (
              <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
                Requires human user-management permission.
              </p>
            )}
          </div>
        </div>

        <aside className="sticky-drawer" aria-label="Invite team member or buyer">
          <div className="surface-card" style={{ padding: "18px", display: "grid", gap: "12px" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 style={{ margin: 0, font: "600 15px/1.3 var(--font-family-display)" }}>
                Send Invitation
              </h2>
              <StatusBadge label="Human only" tone="warning" icon="shield-check" />
            </div>

            {!canManageUsers ? (
              <EmptyState
                icon="lock"
                title="Invitations restricted"
                description="Only authorized human managers can invite new accounts."
              />
            ) : (
              <form onSubmit={handleInviteSubmit} style={{ display: "grid", gap: "10px" }}>
                <label className="field">
                  <span>Email address</span>
                  <input
                    className="input"
                    type="email"
                    required
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>Account type</span>
                  <select
                    className="select"
                    value={inviteRole}
                    onChange={(e) =>
                      setInviteRole(
                        e.target.value as "dealership_admin" | "dealership_owner" | "customer",
                      )
                    }
                  >
                    <option value="dealership_admin">
                      {formatLabel(IDENTITY_TYPE_LABELS, "dealership_admin")}
                    </option>
                    <option value="dealership_owner">
                      {formatLabel(IDENTITY_TYPE_LABELS, "dealership_owner")}
                    </option>
                    <option value="customer">
                      {formatLabel(IDENTITY_TYPE_LABELS, "customer")}
                    </option>
                  </select>
                </label>

                {inviteRole !== "customer" ? (
                  <div style={{ display: "grid", gap: "6px" }}>
                    <span style={{ fontSize: "13px", fontWeight: 600 }}>Permissions</span>
                    <div
                      style={{
                        maxHeight: "200px",
                        overflowY: "auto",
                        border: "1px solid var(--color-border-subtle)",
                        borderRadius: "var(--radius-md)",
                        padding: "8px 10px",
                        display: "grid",
                        gap: "6px",
                      }}
                    >
                      {ASSIGNABLE_PERMISSIONS.map((code) => (
                        <label
                          key={code}
                          style={{ display: "flex", gap: "8px", alignItems: "center", fontSize: "13px", cursor: "pointer" }}
                        >
                          <input
                            type="checkbox"
                            checked={selectedPermissions.includes(code)}
                            onChange={() => togglePermission(code)}
                          />
                          {formatLabel(PERMISSION_LABELS, code)}
                        </label>
                      ))}
                    </div>
                  </div>
                ) : null}

                <button type="submit" className="btn btn-primary" disabled={inviteMutation.isPending}>
                  <Icon name="send" size={15} />
                  {inviteMutation.isPending ? "Creating…" : "Create invitation"}
                </button>
              </form>
            )}

            {lastInviteResult ? (
              <div className="alert-banner alert-banner-info" style={{ fontSize: "13px", display: "grid", gap: "6px" }}>
                <strong>Invitation #{lastInviteResult.invitation_id} created</strong>
                {lastInviteResult.invitation_token === null ? (
                  <span>
                    For security, raw invitation tokens are withheld in production (out-of-band delivery required).
                  </span>
                ) : (
                  <>
                    <span>Local dev token (share once):</span>
                    <code className="json-diff-box" style={{ maxHeight: "80px" }}>
                      {lastInviteResult.invitation_token}
                    </code>
                  </>
                )}
              </div>
            ) : null}
          </div>
        </aside>
      </div>

      <ConfirmDialog
        open={pendingStatusToggle !== null}
        title={
          pendingStatusToggle?.isActive
            ? `Activate user #${pendingStatusToggle.userId}?`
            : `Deactivate user #${pendingStatusToggle?.userId}?`
        }
        description={
          pendingStatusToggle?.isActive
            ? "This user will be able to sign in to your dealership again."
            : "This immediately revokes all active refresh tokens and sessions for this account."
        }
        tone={pendingStatusToggle?.isActive ? "primary" : "danger"}
        confirmLabel="Confirm"
        isBusy={statusMutation.isPending}
        onCancel={() => setPendingStatusToggle(null)}
        onConfirm={() => pendingStatusToggle && statusMutation.mutate(pendingStatusToggle)}
      />
    </section>
  );
}
