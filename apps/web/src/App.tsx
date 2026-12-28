import { lazy, Suspense, useEffect, type ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { IconSprite } from "@/components/icons/IconSprite";
import { AppErrorBoundary } from "@/components/ui/AppErrorBoundary";
import { ToastHost } from "@/components/ui/ToastHost";
import {
  RequireCustomer,
  RequireWorkspaceStaff,
} from "@/components/layout/RouteGuards";
import { AuthenticationPage } from "@/features/authentication/AuthenticationPage";
import { authenticationApi } from "@/lib/api/endpoints/authenticationApi";
import { refreshAccessTokenSingleFlight } from "@/lib/api/httpClient";
import { useAuthSessionStore } from "@/stores/authSessionStore";

// Route-level code splitting keeps staff workspace chunks strictly separated from Customer Portal.
const LandingPage = lazy(() =>
  import("@/features/landing/LandingPage").then((m) => ({
    default: m.LandingPage,
  })),
);
const WorkspaceShell = lazy(() =>
  import("@/components/layout/WorkspaceShell").then((m) => ({
    default: m.WorkspaceShell,
  })),
);
const LeadRecoveryDashboardPage = lazy(() =>
  import("@/features/lead-recovery/LeadRecoveryDashboardPage").then((m) => ({
    default: m.LeadRecoveryDashboardPage,
  })),
);
const LeadReviewPage = lazy(() =>
  import("@/features/lead-review/LeadReviewPage").then((m) => ({
    default: m.LeadReviewPage,
  })),
);
const AgentTracePage = lazy(() =>
  import("@/features/agent-trace/AgentTracePage").then((m) => ({
    default: m.AgentTracePage,
  })),
);
const AgentActivityPage = lazy(() =>
  import("@/features/agent-activity/AgentActivityPage").then((m) => ({
    default: m.AgentActivityPage,
  })),
);
const VehicleInventoryPage = lazy(() =>
  import("@/features/inventory/VehicleInventoryPage").then((m) => ({
    default: m.VehicleInventoryPage,
  })),
);
const TestDriveSchedulePage = lazy(() =>
  import("@/features/test-drives/TestDriveSchedulePage").then((m) => ({
    default: m.TestDriveSchedulePage,
  })),
);
const CommsAndSupportPage = lazy(() =>
  import("@/features/communications/CommsAndSupportPage").then((m) => ({
    default: m.CommsAndSupportPage,
  })),
);
const PolicyKnowledgeBasePage = lazy(() =>
  import("@/features/policies/PolicyKnowledgeBasePage").then((m) => ({
    default: m.PolicyKnowledgeBasePage,
  })),
);
const OwnerCommandCentrePage = lazy(() =>
  import("@/features/owner-command/OwnerCommandCentrePage").then((m) => ({
    default: m.OwnerCommandCentrePage,
  })),
);
const TeamAndAgentsPage = lazy(() =>
  import("@/features/team-governance/TeamAndAgentsPage").then((m) => ({
    default: m.TeamAndAgentsPage,
  })),
);
const SavitarStudioPage = lazy(() =>
  import("@/features/savitar-studio/SavitarStudioPage").then((m) => ({
    default: m.SavitarStudioPage,
  })),
);
const CustomerPortalShell = lazy(() =>
  import("@/components/layout/CustomerPortalShell").then((m) => ({
    default: m.CustomerPortalShell,
  })),
);
const CustomerPortalPage = lazy(() =>
  import("@/features/customer-portal/CustomerPortalPage").then((m) => ({
    default: m.CustomerPortalPage,
  })),
);

function RouteLoadingFallback(): ReactNode {
  return (
    <main style={{ maxWidth: "460px", margin: "120px auto", padding: "0 20px", textAlign: "center" }}>
      <p style={{ color: "var(--color-text-secondary)", fontSize: "14px" }}>
        Loading workspace…
      </p>
    </main>
  );
}

function BootstrapPlaceholder(): ReactNode {
  return (
    <main style={{ maxWidth: "460px", margin: "120px auto", padding: "0 20px", textAlign: "center" }}>
      <p style={{ color: "var(--color-text-secondary)", fontSize: "14px" }}>
        Verifying your dealership session…
      </p>
    </main>
  );
}

export function App(): ReactNode {
  const isBootstrapped = useAuthSessionStore((state) => state.isBootstrapped);
  const actor = useAuthSessionStore((state) => state.actor);

  useEffect(() => {
    let cancelled = false;
    async function restoreSession(): Promise<void> {
      const state = useAuthSessionStore.getState();
      if (!state.refreshToken) {
        state.markBootstrapped();
        return;
      }
      const freshAccessToken = await refreshAccessTokenSingleFlight();
      if (!freshAccessToken) {
        if (!cancelled) useAuthSessionStore.getState().clearSession();
        return;
      }
      try {
        const verifiedActor = await authenticationApi.getCurrentActor();
        if (!cancelled) {
          useAuthSessionStore.getState().setActor(verifiedActor);
        }
      } catch {
        if (!cancelled) {
          useAuthSessionStore.getState().clearSession();
        }
      }
    }
    void restoreSession();
    return () => {
      cancelled = true;
    };
  }, []);

  if (!isBootstrapped) {
    return (
      <>
        <IconSprite />
        <BootstrapPlaceholder />
      </>
    );
  }

  const defaultRoute = actor
    ? actor.identity_type === "customer"
      ? "/portal"
      : "/workspace/leads"
    : "/auth/sign-in";

  return (
    <AppErrorBoundary>
      <IconSprite />
      <Suspense fallback={<RouteLoadingFallback />}>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/auth/sign-in" element={<AuthenticationPage initialTab="sign-in" />} />
          <Route path="/auth/register" element={<AuthenticationPage initialTab="register" />} />
          <Route path="/auth/invite" element={<AuthenticationPage initialTab="invite" />} />
          <Route path="/auth/reset" element={<AuthenticationPage initialTab="reset" />} />

          <Route
            path="/workspace"
            element={
              <RequireWorkspaceStaff>
                <WorkspaceShell />
              </RequireWorkspaceStaff>
            }
          >
            <Route index element={<Navigate to="/workspace/leads" replace />} />
            <Route path="leads" element={<LeadRecoveryDashboardPage />} />
            <Route path="leads/:leadId" element={<LeadReviewPage />} />
            <Route path="traces/:runUuid" element={<AgentTracePage />} />
            <Route path="activity" element={<AgentActivityPage />} />
            <Route path="inventory" element={<VehicleInventoryPage />} />
            <Route path="test-drives" element={<TestDriveSchedulePage />} />
            <Route path="communications" element={<CommsAndSupportPage />} />
            <Route path="policies" element={<PolicyKnowledgeBasePage />} />
            <Route path="owner" element={<OwnerCommandCentrePage />} />
            <Route path="team" element={<TeamAndAgentsPage />} />
            <Route path="savitar" element={<SavitarStudioPage />} />
          </Route>

          <Route
            path="/portal/*"
            element={
              <RequireCustomer>
                <CustomerPortalShell>
                  <CustomerPortalPage />
                </CustomerPortalShell>
              </RequireCustomer>
            }
          />
          <Route path="*" element={<Navigate to={defaultRoute} replace />} />
        </Routes>
      </Suspense>
      <ToastHost />
    </AppErrorBoundary>
  );
}
