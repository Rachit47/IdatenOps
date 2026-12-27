import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { EmptyState } from "@/components/ui/EmptyState";
import { formatLabel, PERMISSION_LABELS } from "@/lib/formatters/labels";

interface GuardProps {
  children: ReactNode;
}

export function RequireAuthenticated({ children }: GuardProps): ReactNode {
  const actor = useAuthSessionStore((state) => state.actor);
  const location = useLocation();

  if (!actor) {
    const next = encodeURIComponent(`${location.pathname}${location.search}`);
    return <Navigate to={`/auth/sign-in?next=${next}`} replace />;
  }
  return children;
}

export function RequireCustomer({ children }: GuardProps): ReactNode {
  const actor = useAuthSessionStore((state) => state.actor);
  const location = useLocation();

  if (!actor) {
    const next = encodeURIComponent(`${location.pathname}${location.search}`);
    return <Navigate to={`/auth/sign-in?next=${next}`} replace />;
  }
  if (actor.identity_type !== "customer") {
    return <Navigate to="/workspace/leads" replace />;
  }
  return children;
}

export function RequireWorkspaceStaff({ children }: GuardProps): ReactNode {
  const actor = useAuthSessionStore((state) => state.actor);
  const location = useLocation();

  if (!actor) {
    const next = encodeURIComponent(`${location.pathname}${location.search}`);
    return <Navigate to={`/auth/sign-in?next=${next}`} replace />;
  }
  if (actor.identity_type === "customer") {
    return <Navigate to="/portal" replace />;
  }
  return children;
}

interface RequirePermissionProps {
  permission: string;
  humanOnly?: boolean;
  children: ReactNode;
}

export function RequirePermission({
  permission,
  humanOnly = false,
  children,
}: RequirePermissionProps): ReactNode {
  const actor = useAuthSessionStore((state) => state.actor);
  const hasPermission = useAuthSessionStore((state) => state.hasPermission);
  const isHumanActor = useAuthSessionStore((state) => state.isHumanActor);

  if (!actor) {
    return <Navigate to="/auth/sign-in" replace />;
  }
  if (humanOnly && !isHumanActor()) {
    return (
      <EmptyState
        icon="lock"
        title="Human approval required"
        description="This action can only be performed by a signed-in human team member, never by an automated identity."
      />
    );
  }
  if (!hasPermission(permission)) {
    const friendlyPermission = formatLabel(PERMISSION_LABELS, permission);
    return (
      <EmptyState
        icon="tenant-shield"
        title="You don’t have access to this section"
        description={`Your account needs the "${friendlyPermission}" permission. Ask your dealership owner if you need access.`}
      />
    );
  }
  return children;
}
