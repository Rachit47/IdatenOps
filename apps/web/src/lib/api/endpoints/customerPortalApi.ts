import { apiRequest } from "@/lib/api/httpClient";
import type {
  CustomerEnquirySummary,
  CustomerNotification,
  CustomerPreferencesUpdateRequest,
  CustomerProfile,
  PublicVehicleRecord,
  SupportConversation,
  SupportMessage,
} from "@/types/customerPortal";

export const customerPortalApi = {
  getProfile(): Promise<CustomerProfile> {
    return apiRequest<CustomerProfile>("/api/v1/customer/profile");
  },

  updatePreferences(
    payload: CustomerPreferencesUpdateRequest,
  ): Promise<CustomerProfile> {
    return apiRequest<CustomerProfile>("/api/v1/customer/preferences", {
      method: "PATCH",
      body: payload,
    });
  },

  browseVehicles(params?: {
    body_type?: string;
    make?: string;
    page?: number;
    page_size?: number;
  }): Promise<PublicVehicleRecord[]> {
    return apiRequest<PublicVehicleRecord[]>("/api/v1/customer/vehicles", {
      query: {
        body_type: params?.body_type || undefined,
        make: params?.make || undefined,
        page: params?.page ?? 1,
        page_size: params?.page_size ?? 20,
      },
    });
  },

  compareVehicles(listingIds: number[]): Promise<PublicVehicleRecord[]> {
    return apiRequest<PublicVehicleRecord[]>("/api/v1/customer/vehicles/compare", {
      method: "POST",
      body: { listing_ids: listingIds },
    });
  },

  submitEnquiry(payload: {
    location_id: number;
    listing_id?: number | null;
    message: string;
  }): Promise<{ lead_id: number; lead_code: string; stage: string }> {
    return apiRequest<{ lead_id: number; lead_code: string; stage: string }>(
      "/api/v1/customer/enquiries",
      { method: "POST", body: payload },
    );
  },

  listMyEnquiries(): Promise<CustomerEnquirySummary[]> {
    return apiRequest<CustomerEnquirySummary[]>("/api/v1/customer/enquiries");
  },

  listMyNotifications(): Promise<CustomerNotification[]> {
    return apiRequest<CustomerNotification[]>("/api/v1/customer/notifications");
  },

  startSupportConversation(payload: {
    subject: string;
    body: string;
  }): Promise<{ conversation: SupportConversation; message: SupportMessage }> {
    return apiRequest<{ conversation: SupportConversation; message: SupportMessage }>(
      "/api/v1/customer/support",
      { method: "POST", body: payload },
    );
  },

  replySupport(conversationId: number, body: string): Promise<SupportMessage> {
    return apiRequest<SupportMessage>(
      `/api/v1/customer/support/${conversationId}/reply`,
      { method: "POST", body: { body } },
    );
  },

  escalateSupport(conversationId: number): Promise<SupportConversation> {
    return apiRequest<SupportConversation>(
      `/api/v1/customer/support/${conversationId}/escalate`,
      { method: "POST" },
    );
  },
};
