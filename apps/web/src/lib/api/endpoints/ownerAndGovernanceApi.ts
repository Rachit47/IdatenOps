import { apiRequest } from "@/lib/api/httpClient";
import type {
  AutonomyLevel,
  DealershipProfile,
  InvitationCreateRequest,
  InvitationCreateResponse,
  MemoryEntryRecord,
  MemoryScope,
  OwnerDashboardSnapshot,
  RetailLocationRecord,
  TeamRecord,
  WorkflowControlRecord,
  WorkflowControlState,
} from "@/types/governance";

export const ownerAndGovernanceApi = {
  getOwnerDashboard(): Promise<OwnerDashboardSnapshot> {
    return apiRequest<OwnerDashboardSnapshot>("/api/v1/owner/dashboard");
  },

  listWorkflowControls(): Promise<WorkflowControlRecord[]> {
    return apiRequest<WorkflowControlRecord[]>("/api/v1/owner/workflows");
  },

  updateWorkflowControl(
    workflowCode: string,
    payload: {
      autonomy_level: AutonomyLevel;
      control_state: WorkflowControlState;
      reason_note?: string;
    },
  ): Promise<WorkflowControlRecord> {
    return apiRequest<WorkflowControlRecord>(
      `/api/v1/owner/workflows/${encodeURIComponent(workflowCode)}`,
      {
        method: "PUT",
        body: {
          autonomy_level: payload.autonomy_level,
          control_state: payload.control_state,
          reason_note: payload.reason_note?.trim() || undefined,
        },
      },
    );
  },

  getPlatformMetrics(): Promise<Record<string, unknown>> {
    return apiRequest<Record<string, unknown>>("/api/v1/observability/metrics");
  },

  getDealershipProfile(): Promise<DealershipProfile> {
    return apiRequest<DealershipProfile>("/api/v1/dealerships/me");
  },

  listLocations(): Promise<RetailLocationRecord[]> {
    return apiRequest<RetailLocationRecord[]>("/api/v1/locations");
  },

  createLocation(payload: {
    location_code: string;
    location_name: string;
    city: string;
    state: string;
  }): Promise<{ location_id: number }> {
    return apiRequest<{ location_id: number }>("/api/v1/locations", {
      method: "POST",
      body: payload,
    });
  },

  listTeams(): Promise<TeamRecord[]> {
    return apiRequest<TeamRecord[]>("/api/v1/teams");
  },

  createTeam(payload: {
    team_code: string;
    display_name: string;
    location_id?: number | null;
  }): Promise<{ team_id: number }> {
    return apiRequest<{ team_id: number }>("/api/v1/teams", {
      method: "POST",
      body: payload,
    });
  },

  assignUserToTeam(teamId: number, userId: number): Promise<{ assigned: boolean }> {
    return apiRequest<{ assigned: boolean }>(`/api/v1/teams/${teamId}/members`, {
      method: "POST",
      body: { user_id: userId },
    });
  },

  createInvitation(payload: InvitationCreateRequest): Promise<InvitationCreateResponse> {
    return apiRequest<InvitationCreateResponse>("/api/v1/auth/invitations", {
      method: "POST",
      body: payload,
    });
  },

  setUserActiveStatus(
    userId: number,
    isActive: boolean,
  ): Promise<Record<string, unknown>> {
    return apiRequest<Record<string, unknown>>(`/api/v1/auth/users/${userId}/status`, {
      method: "PATCH",
      body: { is_active: isActive },
    });
  },

  listMemory(scope: MemoryScope): Promise<MemoryEntryRecord[]> {
    return apiRequest<MemoryEntryRecord[]>(`/api/v1/assistant/memory/${scope}`);
  },

  upsertMemory(
    scope: MemoryScope,
    memoryKey: string,
    memoryValue: Record<string, unknown>,
  ): Promise<MemoryEntryRecord> {
    return apiRequest<MemoryEntryRecord>(`/api/v1/assistant/memory/${scope}`, {
      method: "PUT",
      body: { memory_key: memoryKey.trim(), memory_value: memoryValue },
    });
  },

  deleteMemory(scope: MemoryScope, memoryKey: string): Promise<{ deleted: boolean }> {
    return apiRequest<{ deleted: boolean }>(
      `/api/v1/assistant/memory/${scope}/${encodeURIComponent(memoryKey)}`,
      { method: "DELETE" },
    );
  },
};
