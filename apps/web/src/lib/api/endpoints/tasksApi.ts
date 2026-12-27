import { apiRequest } from "@/lib/api/httpClient";
import type { FollowUpTaskRecord, TaskStatus } from "@/types/crm";

export const tasksApi = {
  listTasks(params?: {
    lead_id?: number;
    status?: TaskStatus;
    overdue_only?: boolean;
  }): Promise<FollowUpTaskRecord[]> {
    return apiRequest<FollowUpTaskRecord[]>("/api/v1/tasks", {
      query: {
        lead_id: params?.lead_id,
        task_status: params?.status,
        overdue_only: params?.overdue_only ? true : undefined,
      },
    });
  },

  updateTaskStatus(
    taskId: number,
    newStatus: TaskStatus,
    completionNote?: string,
  ): Promise<FollowUpTaskRecord> {
    return apiRequest<FollowUpTaskRecord>(`/api/v1/tasks/${taskId}/status`, {
      method: "PATCH",
      body: {
        task_status: newStatus,
        completion_note: completionNote?.trim() || undefined,
      },
    });
  },
};
