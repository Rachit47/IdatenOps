import { create } from "zustand";
import type { AuthenticatedActor, TokenPair, UserPublicProfile } from "@/types/auth";

const REFRESH_STORAGE_KEY = "idatenops_refresh_token";

function readStoredRefreshToken(): string | null {
  try {
    return window.sessionStorage.getItem(REFRESH_STORAGE_KEY);
  } catch {
    return null;
  }
}

function writeStoredRefreshToken(token: string | null): void {
  try {
    if (token) {
      window.sessionStorage.setItem(REFRESH_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(REFRESH_STORAGE_KEY);
    }
  } catch {
    // Ignore storage restriction errors (e.g. strict privacy modes).
  }
}

function actorFromProfile(profile: UserPublicProfile): AuthenticatedActor {
  return {
    user_id: profile.user_id,
    tenant_id: profile.tenant_id,
    identity_type: profile.identity_type,
    email: profile.email,
    display_name: profile.display_name,
    permissions: profile.permissions,
    team_ids: profile.team_ids,
    location_ids: profile.location_ids,
    linked_prospect_id: profile.linked_prospect_id,
    linked_team_member_id: profile.linked_team_member_id,
    acting_agent_code: null,
    requesting_user_id: null,
  };
}

interface AuthSessionState {
  // Access JWT is kept strictly in memory — never written to localStorage/sessionStorage.
  accessToken: string | null;
  refreshToken: string | null;
  actor: AuthenticatedActor | null;
  activeTenantOverrideId: number | null;
  isBootstrapped: boolean;
  setSession: (tokens: TokenPair, profile: UserPublicProfile) => void;
  setTokens: (tokens: TokenPair) => void;
  setActor: (actor: AuthenticatedActor) => void;
  setActiveTenantOverride: (tenantId: number | null) => void;
  markBootstrapped: () => void;
  clearSession: () => void;
  hasPermission: (permissionCode: string) => boolean;
  isHumanActor: () => boolean;
}

export const useAuthSessionStore = create<AuthSessionState>((set, get) => ({
  accessToken: null,
  refreshToken: readStoredRefreshToken(),
  actor: null,
  activeTenantOverrideId: null,
  isBootstrapped: false,

  setSession: (tokens, profile) => {
    writeStoredRefreshToken(tokens.refresh_token);
    set({
      accessToken: tokens.access_token,
      refreshToken: tokens.refresh_token,
      actor: actorFromProfile(profile),
      isBootstrapped: true,
    });
  },

  setTokens: (tokens) => {
    writeStoredRefreshToken(tokens.refresh_token);
    set({
      accessToken: tokens.access_token,
      refreshToken: tokens.refresh_token,
    });
  },

  setActor: (actor) => set({ actor, isBootstrapped: true }),

  setActiveTenantOverride: (tenantId) => set({ activeTenantOverrideId: tenantId }),

  markBootstrapped: () => set({ isBootstrapped: true }),

  clearSession: () => {
    writeStoredRefreshToken(null);
    set({
      accessToken: null,
      refreshToken: null,
      actor: null,
      activeTenantOverrideId: null,
      isBootstrapped: true,
    });
  },

  hasPermission: (permissionCode) => {
    const actor = get().actor;
    if (!actor) return false;
    return (
      actor.identity_type === "platform_admin" ||
      actor.permissions.includes(permissionCode)
    );
  },

  isHumanActor: () => {
    const actor = get().actor;
    if (!actor) return false;
    return (
      actor.identity_type !== "ai_agent" && actor.identity_type !== "system"
    );
  },
}));
