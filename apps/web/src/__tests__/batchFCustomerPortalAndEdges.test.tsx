import { describe, expect, it, vi, beforeEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, act, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthenticationPage } from "@/features/authentication/AuthenticationPage";
import { CustomerPortalPage } from "@/features/customer-portal/CustomerPortalPage";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { authenticationApi } from "@/lib/api/endpoints/authenticationApi";
import { customerPortalApi } from "@/lib/api/endpoints/customerPortalApi";
import { mapHttpError, mapNetworkError } from "@/lib/api/errorMapper";
import { useAuthSessionStore } from "@/stores/authSessionStore";

function renderWithProviders(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Batch F Customer Portal & edge states", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useAuthSessionStore.getState().setActor({
      user_id: 99,
      tenant_id: 1,
      identity_type: "customer",
      email: "buyer@example.in",
      display_name: "Rohan Sharma",
      permissions: ["customer.self"],
      team_ids: [],
      location_ids: [],
      linked_prospect_id: 12,
      linked_team_member_id: null,
      acting_agent_code: null,
      requesting_user_id: null,
    });
  });

  it("renders public vehicles and enquiry flow without staff controls", async () => {
    vi.spyOn(customerPortalApi, "getProfile").mockResolvedValue({
      user_id: 99,
      prospect_id: 12,
      display_name: "Rohan Sharma",
      email: "buyer@example.in",
      city: "Bengaluru",
      preferred_contact_channel: "whatsapp_business",
      contact_permission: "permitted",
    });
    vi.spyOn(customerPortalApi, "browseVehicles").mockResolvedValue([
      {
        listing_id: 21,
        stock_number: "STK-021",
        location_id: 1,
        make: "Tata",
        model_name: "Nexon EV",
        variant: "Empowered",
        fuel_type: "electric",
        transmission: "automatic",
        body_type: "suv",
        registration_year: 2025,
        odometer_km: 4500,
        asking_price: 1750000,
        condition_grade: "excellent",
        inspection_status: "passed",
        listing_status: "available",
        is_test_drive_ready: true,
        photo_keys: [],
      },
    ]);
    const enquirySpy = vi.spyOn(customerPortalApi, "submitEnquiry").mockResolvedValue({
      lead_id: 44,
      lead_code: "LD-0044",
      stage: "new",
    });

    const view = renderWithProviders(<CustomerPortalPage />);
    expect(await view.findByText("Tata Nexon EV")).toBeInTheDocument();
    expect(view.queryByText(/Owner Command Centre/i)).not.toBeInTheDocument();
    expect(view.queryByText(/Private Staff Notes/i)).not.toBeInTheDocument();

    await act(async () => {
      view.getByRole("button", { name: "Enquire" }).click();
    });
    const textarea = await view.findByPlaceholderText(/schedule a test drive/i);
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(
        window.HTMLTextAreaElement.prototype,
        "value",
      )?.set;
      setter?.call(textarea, "Interested in a test drive this weekend.");
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => {
      view.getByRole("button", { name: "Send enquiry" }).click();
    });
    await vi.waitFor(() => {
      expect(enquirySpy).toHaveBeenCalledWith({
        location_id: 1,
        listing_id: 21,
        message: "Interested in a test drive this weekend.",
      });
    });
  });

  it("maps 403, 409, 429, and offline errors cleanly in ErrorBanner", () => {
    const err403 = mapHttpError(403, { error: { code: "human_actor_required", message: "Human approval only.", request_id: "req-403" } });
    expect(err403.title).toBe("Human approval required");

    const err409 = mapHttpError(409, { error: { code: "vehicle_checked_out", message: "Car is out.", request_id: "req-409" } });
    expect(err409.title).toBe("Vehicle currently out on test drive");

    const headers429 = new Headers({ "retry-after": "30" });
    const err429 = mapHttpError(429, null, headers429);
    expect(err429.message).toContain("30 seconds");

    const offline = mapNetworkError(new TypeError("Failed to fetch"));
    expect(offline.isNetworkError).toBe(true);

    const view = render(<ErrorBanner error={err409} />);
    expect(view.getByRole("alert")).toHaveTextContent("Vehicle currently out on test drive");
    expect(view.getByText(/Ref: req-409/)).toBeInTheDocument();
  });

  it("renders 422 field validation errors in ErrorBanner and inline on Accept Invite tab", async () => {
    const err422 = mapHttpError(422, {
      error: {
        code: "validation_error",
        message: "Request validation failed.",
        request_id: "req-422",
        details: [
          { loc: ["body", "password"], msg: "String should have at least 10 characters", type: "string_too_short" },
          { loc: ["body", "display_name"], msg: "String should have at least 1 character", type: "string_too_short" },
        ],
      },
    });

    const banner = render(<ErrorBanner error={err422} />);
    expect(banner.getByText(/Password:/)).toBeInTheDocument();
    expect(banner.getByText(/String should have at least 10 characters/)).toBeInTheDocument();
    expect(banner.getByText(/Display name:/)).toBeInTheDocument();
    banner.unmount();

    const hiddenBanner = render(<ErrorBanner error={err422} showFieldErrors={false} />);
    expect(hiddenBanner.queryByText(/Password:/)).not.toBeInTheDocument();
    hiddenBanner.unmount();

    vi.spyOn(authenticationApi, "acceptInvitation").mockRejectedValue(err422);
    const page = renderWithProviders(<AuthenticationPage initialTab="invite" />);
    fireEvent.change(page.getByLabelText("Invitation token"), { target: { value: "tok_1234567890123456" } });
    fireEvent.change(page.getByLabelText("Your full name"), { target: { value: "" } });
    fireEvent.change(page.getByLabelText(/Choose password/), { target: { value: "short1" } });
    fireEvent.click(page.getByRole("button", { name: "Activate account" }));

    await waitFor(() => {
      expect(page.getByText("String should have at least 10 characters")).toBeInTheDocument();
      expect(page.getByText("String should have at least 1 character")).toBeInTheDocument();
      expect(page.getByLabelText(/Choose password/)).toHaveAttribute("aria-invalid", "true");
    });
  });
});
