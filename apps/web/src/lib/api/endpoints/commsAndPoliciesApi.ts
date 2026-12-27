import { apiRequest } from "@/lib/api/httpClient";
import type {
  CommChannel,
  DeliveryRecord,
  DispatchMessageRequest,
  IngestionJobRecord,
  PolicyAudience,
  PolicyStatus,
  PolicyVersionRecord,
} from "@/types/operations";

export const commsAndPoliciesApi = {
  dispatchMessage(payload: DispatchMessageRequest): Promise<DeliveryRecord> {
    return apiRequest<DeliveryRecord>("/api/v1/communications/dispatch", {
      method: "POST",
      body: payload,
    });
  },

  recordOptOut(params: {
    prospect_id: number;
    channel: CommChannel | "all";
    reason?: string;
  }): Promise<{ opted_out: boolean }> {
    return apiRequest<{ opted_out: boolean }>("/api/v1/communications/opt-out", {
      method: "POST",
      body: {
        prospect_id: params.prospect_id,
        channel: params.channel,
        reason: params.reason?.trim() || undefined,
      },
    });
  },

  getCommunicationHistory(
    prospectId: number,
    limit = 50,
  ): Promise<DeliveryRecord[]> {
    return apiRequest<DeliveryRecord[]>(
      `/api/v1/communications/history/${prospectId}`,
      { query: { limit } },
    );
  },

  listPolicyVersions(params?: {
    document_code?: string;
    policy_status?: PolicyStatus | "";
    audience?: PolicyAudience | "";
  }): Promise<PolicyVersionRecord[]> {
    return apiRequest<PolicyVersionRecord[]>("/api/v1/policies/versions", {
      query: {
        document_code: params?.document_code || undefined,
        policy_status: params?.policy_status || undefined,
        audience: params?.audience || undefined,
      },
    });
  },

  updatePolicyStatus(
    policyDocumentId: number,
    status: PolicyStatus,
  ): Promise<PolicyVersionRecord> {
    return apiRequest<PolicyVersionRecord>(
      `/api/v1/policies/${policyDocumentId}/status`,
      { method: "PATCH", body: { status } },
    );
  },

  listFailedIngestions(): Promise<IngestionJobRecord[]> {
    return apiRequest<IngestionJobRecord[]>("/api/v1/policies/failed-ingestions");
  },
};
