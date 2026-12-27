import { apiRequest } from "@/lib/api/httpClient";
import type { PaginatedResponse } from "@/types/api";
import type {
  DuplicateCandidate,
  LeadCreateRequest,
  LeadFilterQuery,
  LeadNoteRecord,
  LeadRecord,
  LeadStage,
  ProspectCreateRequest,
  ProspectRecord,
} from "@/types/crm";

export const crmApi = {
  listLeads(query: LeadFilterQuery = {}): Promise<PaginatedResponse<LeadRecord>> {
    return apiRequest<PaginatedResponse<LeadRecord>>("/api/v1/leads", {
      query: {
        stage: query.stage || undefined,
        location_id: query.location_id ?? undefined,
        preferred_body_type: query.preferred_body_type || undefined,
        search: query.search || undefined,
        overdue_only: query.overdue_only ? true : undefined,
        sort_by: query.sort_by,
        sort_dir: query.sort_dir,
        page: query.page ?? 1,
        page_size: query.page_size ?? 25,
      },
    });
  },

  getPipelineSummary(): Promise<Record<string, number>> {
    return apiRequest<Record<string, number>>("/api/v1/leads/pipeline");
  },

  getLead(leadId: number): Promise<LeadRecord> {
    return apiRequest<LeadRecord>(`/api/v1/leads/${leadId}`);
  },

  createProspect(payload: ProspectCreateRequest): Promise<ProspectRecord> {
    return apiRequest<ProspectRecord>("/api/v1/prospects", {
      method: "POST",
      body: payload,
    });
  },

  checkDuplicates(
    prospectId: number,
    primaryListingId?: number | null,
  ): Promise<DuplicateCandidate[]> {
    return apiRequest<DuplicateCandidate[]>("/api/v1/leads/duplicates", {
      query: {
        prospect_id: prospectId,
        primary_listing_id: primaryListingId ?? undefined,
      },
    });
  },

  createLead(
    payload: LeadCreateRequest,
    allowDuplicate = false,
  ): Promise<LeadRecord> {
    return apiRequest<LeadRecord>("/api/v1/leads", {
      method: "POST",
      query: allowDuplicate ? { allow_duplicate: true } : undefined,
      body: payload,
    });
  },

  transitionStage(
    leadId: number,
    newStage: LeadStage,
    reason?: string,
  ): Promise<LeadRecord> {
    return apiRequest<LeadRecord>(`/api/v1/leads/${leadId}/stage`, {
      method: "PATCH",
      body: { new_stage: newStage, reason: reason?.trim() || undefined },
    });
  },

  assignLead(leadId: number, teamMemberId: number | null): Promise<LeadRecord> {
    return apiRequest<LeadRecord>(`/api/v1/leads/${leadId}/assign`, {
      method: "PATCH",
      body: { team_member_id: teamMemberId },
    });
  },

  listNotes(leadId: number): Promise<LeadNoteRecord[]> {
    return apiRequest<LeadNoteRecord[]>(`/api/v1/leads/${leadId}/notes`);
  },

  addNote(leadId: number, noteText: string, isPrivate = true): Promise<LeadNoteRecord> {
    return apiRequest<LeadNoteRecord>(`/api/v1/leads/${leadId}/notes`, {
      method: "POST",
      body: { note_text: noteText, is_private: isPrivate },
    });
  },
};
