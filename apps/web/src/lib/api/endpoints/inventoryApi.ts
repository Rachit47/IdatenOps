import { apiRequest } from "@/lib/api/httpClient";
import type { PaginatedResponse } from "@/types/api";
import type {
  InspectionStatus,
  InventoryFilterQuery,
  ListingStatus,
  VehicleListingCreateRequest,
  VehicleListingRecord,
  VehicleModelCreateRequest,
} from "@/types/operations";

export const inventoryApi = {
  listListings(
    query: InventoryFilterQuery = {},
  ): Promise<PaginatedResponse<VehicleListingRecord>> {
    return apiRequest<PaginatedResponse<VehicleListingRecord>>(
      "/api/v1/inventory/listings",
      {
        query: {
          location_id: query.location_id ?? undefined,
          make: query.make || undefined,
          body_type: query.body_type || undefined,
          listing_status: query.listing_status || undefined,
          inspection_status: query.inspection_status || undefined,
          min_price: query.min_price ?? undefined,
          max_price: query.max_price ?? undefined,
          page: query.page ?? 1,
          page_size: query.page_size ?? 25,
        },
      },
    );
  },

  findAlternatives(params: {
    exclude_listing_id?: number;
    body_type?: string;
    max_price?: number;
    limit?: number;
  }): Promise<VehicleListingRecord[]> {
    return apiRequest<VehicleListingRecord[]>("/api/v1/inventory/alternatives", {
      query: {
        exclude_listing_id: params.exclude_listing_id,
        body_type: params.body_type || undefined,
        max_price: params.max_price,
        limit: params.limit ?? 5,
      },
    });
  },

  createModel(payload: VehicleModelCreateRequest): Promise<{ vehicle_model_id: number }> {
    return apiRequest<{ vehicle_model_id: number }>("/api/v1/inventory/models", {
      method: "POST",
      body: payload,
    });
  },

  createListing(payload: VehicleListingCreateRequest): Promise<VehicleListingRecord> {
    return apiRequest<VehicleListingRecord>("/api/v1/inventory/listings", {
      method: "POST",
      body: payload,
    });
  },

  updateListingStatus(
    listingId: number,
    listingStatus: ListingStatus,
  ): Promise<VehicleListingRecord> {
    return apiRequest<VehicleListingRecord>(
      `/api/v1/inventory/listings/${listingId}/status`,
      {
        method: "PATCH",
        body: { listing_status: listingStatus },
      },
    );
  },

  updateInspectionStatus(
    listingId: number,
    inspectionStatus: InspectionStatus,
  ): Promise<VehicleListingRecord> {
    return apiRequest<VehicleListingRecord>(
      `/api/v1/inventory/listings/${listingId}/inspection`,
      {
        method: "PATCH",
        body: { inspection_status: inspectionStatus },
      },
    );
  },

  updatePublicationStatus(
    listingId: number,
    isPublished: boolean,
  ): Promise<VehicleListingRecord> {
    return apiRequest<VehicleListingRecord>(
      `/api/v1/inventory/listings/${listingId}/publish`,
      {
        method: "PATCH",
        body: { is_published: isPublished },
      },
    );
  },
};
