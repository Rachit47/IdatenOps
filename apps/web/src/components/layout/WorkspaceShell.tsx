import type { ReactNode } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { BrandMark, Icon, type IconName } from "@/components/icons/Icon";
import { BlueprintAmbientField } from "@/components/ui/BlueprintAmbientField";
import { SavitarFloatingHud } from "@/components/savitar/SavitarFloatingHud";
import { authenticationApi } from "@/lib/api/endpoints/authenticationApi";
import { formatLabel, IDENTITY_TYPE_LABELS } from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";

interface NavItem {
  to: string;
  label: string;
  icon: IconName;
  permission?: string;
}

const WORKSPACE_NAV_GROUPS: { heading: string; items: NavItem[] }[] = [
  {
    heading: "Operations",
    items: [
      { to: "/workspace/leads", label: "Lead Recovery", icon: "gauge", permission: "leads.read" },
      { to: "/workspace/inventory", label: "Vehicle Inventory", icon: "car", permission: "inventory.read" },
      { to: "/workspace/test-drives", label: "Test Drives", icon: "key", permission: "bookings.read" },
      { to: "/workspace/communications", label: "Communications", icon: "channel", permission: "comms.read" },
    ],
  },
  {
    heading: "AI & Audit",
    items: [
      { to: "/workspace/savitar", label: "Savitar Studio", icon: "voice", permission: "ai.invoke" },
      { to: "/workspace/activity", label: "Activity Ledger", icon: "ledger", permission: "audit.read" },
      { to: "/workspace/policies", label: "Policy Knowledge", icon: "policy", permission: "policies.read" },
    ],
  },
  {
    heading: "Governance",
    items: [
      { to: "/workspace/owner", label: "Owner Centre", icon: "owner", permission: "owner.dashboard" },
      { to: "/workspace/team", label: "Team & Agents", icon: "team", permission: "locations.read" },
    ],
  },
];

export function WorkspaceShell(): ReactNode {
  const actor = useAuthSessionStore((s) => s.actor);
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const refreshToken = useAuthSessionStore((s) => s.refreshToken);
  const clearSession = useAuthSessionStore((s) => s.clearSession);

  const reducedMotion = useWorkspaceUiStore((s) => s.reducedMotion);
  const setReducedMotion = useWorkspaceUiStore((s) => s.setReducedMotion);

  const handleSignOut = async (): Promise<void> => {
    try {
      if (refreshToken) {
        await authenticationApi.logout(refreshToken);
      }
    } finally {
      clearSession();
    }
  };

  return (
    <div className="workspace-shell" data-reduced-motion={reducedMotion ? "true" : undefined}>
      <BlueprintAmbientField scene="dealership" reducedMotion={reducedMotion} />
      <aside className="workspace-sidebar" aria-label="Workspace navigation">
        <NavLink to="/workspace/leads" className="brand-lockup" style={{ fontSize: "18px" }}>
          <BrandMark brand="idatenops" size={34} />
          <span>
            Idaten<span className="brand-lockup-accent">Ops</span>
          </span>
        </NavLink>

        <div className="workspace-tenant-box">
          <strong>
            <Icon name="tenant-shield" size={14} />
            {actor?.tenant_id ? `Dealership #${actor.tenant_id}` : "Platform Admin"}
          </strong>
          <span>{formatLabel(IDENTITY_TYPE_LABELS, actor?.identity_type)}</span>
        </div>

        <nav style={{ display: "grid", gap: "12px", flex: 1 }}>
          {WORKSPACE_NAV_GROUPS.map((group) => {
            const visibleItems = group.items.filter(
              (item) => !item.permission || hasPermission(item.permission),
            );
            if (visibleItems.length === 0) return null;
            return (
              <div key={group.heading} className="workspace-nav-group">
                <h2>{group.heading}</h2>
                {visibleItems.map((item) => (
                  <NavLink key={item.to} to={item.to} className="workspace-nav-link">
                    <Icon name={item.icon} size={18} />
                    <span>{item.label}</span>
                  </NavLink>
                ))}
              </div>
            );
          })}
        </nav>

        <div className="workspace-sidebar-footer">
          <label className="workspace-motion-toggle">
            <input
              type="checkbox"
              checked={reducedMotion}
              onChange={(e) => setReducedMotion(e.target.checked)}
            />
            <span>Reduced motion</span>
          </label>
          <div className="workspace-operator">
            <strong>{actor?.display_name}</strong>
            <span>{actor?.email}</span>
          </div>
          <button
            type="button"
            className="btn btn-sm btn-full"
            onClick={() => void handleSignOut()}
          >
            <Icon name="logout" size={15} />
            Sign out
          </button>
        </div>
      </aside>

      <main className="workspace-main workspace-content">
        <Outlet />
      </main>

      <SavitarFloatingHud mode="workspace" />
    </div>
  );
}
