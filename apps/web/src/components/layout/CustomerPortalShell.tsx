import type { ReactNode } from "react";
import { BrandMark, Icon } from "@/components/icons/Icon";
import { BlueprintAmbientField } from "@/components/ui/BlueprintAmbientField";
import { SavitarFloatingHud } from "@/components/savitar/SavitarFloatingHud";
import { authenticationApi } from "@/lib/api/endpoints/authenticationApi";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";

interface CustomerPortalShellProps {
  children: ReactNode;
}

/**
 * Isolated Customer Portal shell — imports ZERO staff workspace components or endpoints.
 * Mounts the sandboxed Showroom Assistant orb at bottom-right.
 */
export function CustomerPortalShell({ children }: CustomerPortalShellProps): ReactNode {
  const actor = useAuthSessionStore((s) => s.actor);
  const refreshToken = useAuthSessionStore((s) => s.refreshToken);
  const clearSession = useAuthSessionStore((s) => s.clearSession);
  const reducedMotion = useWorkspaceUiStore((s) => s.reducedMotion);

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
    <div
      style={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}
      data-reduced-motion={reducedMotion ? "true" : undefined}
    >
      <BlueprintAmbientField scene="buyer" reducedMotion={reducedMotion} />
      <header
        style={{
          background: "var(--color-bg-surface)",
          borderBottom: "1px solid var(--color-border-subtle)",
          position: "sticky",
          top: 0,
          zIndex: 20,
        }}
      >
        <div
          style={{
            maxWidth: "1180px",
            margin: "0 auto",
            padding: "12px 20px",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "12px",
            flexWrap: "wrap",
          }}
        >
          <div className="brand-lockup" style={{ fontSize: "19px" }}>
            <BrandMark brand="idatenops" size={32} />
            <span>
              Idaten<span className="brand-lockup-accent">Showroom</span>
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
            <span style={{ fontSize: "13px", color: "var(--color-text-secondary)" }}>
              {actor?.display_name ?? "Buyer"}
            </span>
            <button type="button" className="btn btn-sm" onClick={() => void handleSignOut()}>
              <Icon name="logout" size={15} />
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main
        style={{
          flex: 1,
          width: "100%",
          maxWidth: "1180px",
          margin: "0 auto",
          padding: "24px 20px 96px",
        }}
      >
        {children}
      </main>

      <SavitarFloatingHud mode="customer" />
    </div>
  );
}
