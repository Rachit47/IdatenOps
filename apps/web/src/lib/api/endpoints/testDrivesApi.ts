import { apiRequest } from "@/lib/api/httpClient";
import type {
  BookingLifecycleRecord,
  ConfirmationStatus,
  TestDriveSlotCreateRequest,
  TestDriveSlotRecord,
} from "@/types/operations";

export const testDrivesApi = {
  createSlot(payload: TestDriveSlotCreateRequest): Promise<TestDriveSlotRecord> {
    return apiRequest<TestDriveSlotRecord>("/api/v1/test-drives/slots", {
      method: "POST",
      body: payload,
    });
  },

  listBookingsWithAlerts(): Promise<BookingLifecycleRecord[]> {
    return apiRequest<BookingLifecycleRecord[]>(
      "/api/v1/test-drives/bookings/alerts",
    );
  },

  recordConfirmation(
    bookingId: number,
    status: ConfirmationStatus,
  ): Promise<BookingLifecycleRecord> {
    return apiRequest<BookingLifecycleRecord>(
      `/api/v1/test-drives/bookings/${bookingId}/confirm`,
      { method: "POST", body: { status } },
    );
  },

  checkOutVehicle(bookingId: number): Promise<BookingLifecycleRecord> {
    return apiRequest<BookingLifecycleRecord>(
      `/api/v1/test-drives/bookings/${bookingId}/checkout`,
      { method: "POST" },
    );
  },

  returnVehicle(bookingId: number): Promise<BookingLifecycleRecord> {
    return apiRequest<BookingLifecycleRecord>(
      `/api/v1/test-drives/bookings/${bookingId}/return`,
      { method: "POST" },
    );
  },

  completeBooking(
    bookingId: number,
    completionOutcome: string,
    outcomeNote?: string,
  ): Promise<BookingLifecycleRecord> {
    return apiRequest<BookingLifecycleRecord>(
      `/api/v1/test-drives/bookings/${bookingId}/complete`,
      {
        method: "POST",
        body: {
          completion_outcome: completionOutcome,
          outcome_note: outcomeNote?.trim() || undefined,
        },
      },
    );
  },

  cancelBooking(bookingId: number, reason: string): Promise<BookingLifecycleRecord> {
    return apiRequest<BookingLifecycleRecord>(
      `/api/v1/test-drives/bookings/${bookingId}/cancel`,
      { method: "POST", body: { reason: reason.trim() } },
    );
  },

  markNoShow(bookingId: number): Promise<BookingLifecycleRecord> {
    return apiRequest<BookingLifecycleRecord>(
      `/api/v1/test-drives/bookings/${bookingId}/no-show`,
      { method: "POST" },
    );
  },
};
