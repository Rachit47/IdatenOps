import { apiRequest } from "@/lib/api/httpClient";
import type { AuditRecord, ProposalDecisionResponse } from "@/types/crm";

export const proposalsAndAuditApi = {
  approveProposal(
    proposalId: number,
    decisionNote?: string,
  ): Promise<ProposalDecisionResponse> {
    return apiRequest<ProposalDecisionResponse>(`/api/v1/proposals/${proposalId}/approve`, {
      method: "POST",
      body: { decision_note: decisionNote?.trim() || null },
    });
  },

  rejectProposal(
    proposalId: number,
    decisionNote?: string,
  ): Promise<ProposalDecisionResponse> {
    return apiRequest<ProposalDecisionResponse>(`/api/v1/proposals/${proposalId}/reject`, {
      method: "POST",
      body: { decision_note: decisionNote?.trim() || null },
    });
  },

  listAuditEvents(params?: {
    target_type?: string;
    target_id?: number;
    actor_type?: string;
    limit?: number;
  }): Promise<AuditRecord[]> {
    return apiRequest<AuditRecord[]>("/api/v1/audit/events", {
      query: {
        target_type: params?.target_type || undefined,
        target_id: params?.target_id,
        actor_type: params?.actor_type || undefined,
        limit: params?.limit ?? 50,
      },
    });
  },
};
