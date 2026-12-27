import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { testDrivesApi } from "@/lib/api/endpoints/testDrivesApi";
import { asClientError, makeClientError } from "@/lib/api/errorMapper";
import { formatDateTimeIst } from "@/lib/formatters/datetime";
import {
  BOOKING_STATUS_LABELS,
  CONFIRMATION_STATUS_LABELS,
  formatLabel,
} from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import type { BookingLifecycleRecord, BookingStatus, ConfirmationStatus } from "@/types/operations";

const BOOKING_TONE: Record<BookingStatus, BadgeTone> = {
  scheduled: "info",
  checked_out: "checkedout",
  returned: "agent",
  completed: "success",
  cancelled: "neutral",
  no_show: "danger",
};

type LifecycleAction =
  | { kind: "checkout"; bookingId: number }
  | { kind: "return"; bookingId: number }
  | { kind: "no_show"; bookingId: number }
  | { kind: "complete"; bookingId: number }
  | { kind: "cancel"; bookingId: number };

export function TestDriveSchedulePage(): ReactNode {
  const queryClient = useQueryClient();
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const isHumanActor = useAuthSessionStore((s) => s.isHumanActor);
  const selectedLocationId = useWorkspaceUiStore((s) => s.selectedLocationId);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const canWriteSlots = hasPermission("bookings.write");
  const canLifecycle = hasPermission("bookings.lifecycle");
  const canHumanLifecycle = isHumanActor() && canLifecycle;

  const [actionError, setActionError] = useState<AppClientError | null>(null);
  const [pendingAction, setPendingAction] = useState<LifecycleAction | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  const [completionOutcome, setCompletionOutcome] = useState("interested");
  const [outcomeNote, setOutcomeNote] = useState("");

  // Slot creation state
  const [slotOpen, setSlotOpen] = useState(false);
  const [slotLocationId, setSlotLocationId] = useState(String(selectedLocationId ?? 1));
  const [slotStart, setSlotStart] = useState("");
  const [slotEnd, setSlotEnd] = useState("");
  const [turnaroundMinutes, setTurnaroundMinutes] = useState("15");
  const [slotError, setSlotError] = useState<AppClientError | null>(null);

  // Direct booking action lookup (since full slot/calendar GET is not yet on /api/v1/*)
  const [lookupBookingId, setLookupBookingId] = useState("");
  const [manualConfirmStatus, setManualConfirmStatus] = useState<ConfirmationStatus>("confirmed");

  const alertsQuery = useQuery({
    queryKey: ["test-drives", "alerts"],
    queryFn: () => testDrivesApi.listBookingsWithAlerts(),
  });

  const confirmMutation = useMutation({
    mutationFn: ({ bookingId, status }: { bookingId: number; status: ConfirmationStatus }) =>
      testDrivesApi.recordConfirmation(bookingId, status),
    onSuccess: (updated) => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["test-drives"] });
      pushToast({
        title: `Booking ${updated.booking_code} confirmation saved`,
        description: formatLabel(CONFIRMATION_STATUS_LABELS, updated.customer_confirmation_status),
        tone: "success",
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const lifecycleMutation = useMutation({
    mutationFn: (action: LifecycleAction): Promise<BookingLifecycleRecord> => {
      switch (action.kind) {
        case "checkout":
          return testDrivesApi.checkOutVehicle(action.bookingId);
        case "return":
          return testDrivesApi.returnVehicle(action.bookingId);
        case "no_show":
          return testDrivesApi.markNoShow(action.bookingId);
        case "complete":
          return testDrivesApi.completeBooking(action.bookingId, completionOutcome, outcomeNote);
        case "cancel":
          return testDrivesApi.cancelBooking(action.bookingId, cancelReason);
      }
    },
    onSuccess: (updated) => {
      setPendingAction(null);
      setActionError(null);
      setCancelReason("");
      setOutcomeNote("");
      void queryClient.invalidateQueries({ queryKey: ["test-drives"] });
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      pushToast({
        title: `${updated.booking_code} updated to ${formatLabel(BOOKING_STATUS_LABELS, updated.booking_status)}`,
        tone: "success",
      });
    },
    onError: (err) => {
      setPendingAction(null);
      setActionError(asClientError(err));
      void queryClient.invalidateQueries({ queryKey: ["test-drives"] });
    },
  });

  const createSlotMutation = useMutation({
    mutationFn: () =>
      testDrivesApi.createSlot({
        location_id: Number(slotLocationId) || 1,
        starts_at_utc: new Date(slotStart).toISOString(),
        ends_at_utc: new Date(slotEnd).toISOString(),
        turnaround_buffer_minutes: Math.max(0, Number(turnaroundMinutes) || 15),
      }),
    onSuccess: (slot) => {
      setSlotError(null);
      setSlotOpen(false);
      setSlotStart("");
      setSlotEnd("");
      pushToast({
        title: `Test drive slot ${slot.slot_code} created`,
        description: `Window: ${formatDateTimeIst(slot.starts_at_utc)}`,
        tone: "success",
      });
    },
    onError: (err) => setSlotError(asClientError(err)),
  });

  const validateAndCreateSlot = (): void => {
    setSlotError(null);
    if (!slotStart || !slotEnd) {
      setSlotError(
        makeClientError({
          status: 422,
          code: "validation_error",
          title: "Pick start and end times",
          message: "Both start time and end time are required to open a slot.",
        }),
      );
      return;
    }
    const startMs = new Date(slotStart).getTime();
    const endMs = new Date(slotEnd).getTime();
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) {
      setSlotError(
        makeClientError({
          status: 422,
          code: "invalid_slot_window",
          title: "Check slot timing",
          message: "Slot end time must be after start time.",
        }),
      );
      return;
    }
    createSlotMutation.mutate();
  };

  const handleSlotFormSubmit = (event: FormEvent): void => {
    event.preventDefault();
    validateAndCreateSlot();
  };

  const parsedLookupId = Number(lookupBookingId);
  const validLookupId = Number.isInteger(parsedLookupId) && parsedLookupId > 0 ? parsedLookupId : null;

  return (
    <section aria-labelledby="test-drives-heading">
      <div className="page-header">
        <div>
          <h1 id="test-drives-heading">Test Drive Schedule</h1>
          <p>
            Track overdue vehicle returns, record physical handovers, and enforce the double-checkout lock.
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn" onClick={() => void alertsQuery.refetch()}>
            <Icon name="refresh" size={16} />
            Refresh
          </button>
          {canWriteSlots ? (
            <button type="button" className="btn btn-primary" onClick={() => setSlotOpen(true)}>
              <Icon name="plus" size={16} />
              Open new slot
            </button>
          ) : null}
        </div>
      </div>

      <ErrorBanner error={actionError} />

      <div className="review-split" style={{ marginTop: actionError ? "16px" : 0 }}>
        <div className="table-card">
          <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--color-border-subtle)", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: "15px" }}>Active Alerts & Overdue Handovers</strong>
            <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
              Server locks prevent double check-out
            </span>
          </div>
          {alertsQuery.isError ? (
            <div style={{ padding: "16px" }}>
              <ErrorBanner
                error={asClientError(alertsQuery.error)}
                onRetry={() => void alertsQuery.refetch()}
              />
            </div>
          ) : alertsQuery.isLoading ? (
            <div style={{ padding: "16px" }}>
              <SkeletonTable rows={5} columns={5} />
            </div>
          ) : !alertsQuery.data || alertsQuery.data.length === 0 ? (
            <div style={{ padding: "24px" }}>
              <EmptyState
                icon="key"
                title="All test drives on track"
                description="No overdue returns or unresolved booking outcomes right now."
              />
            </div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Booking</th>
                  <th>Status</th>
                  <th>Confirmation</th>
                  <th>Slot end (IST)</th>
                  <th>Handover actions</th>
                </tr>
              </thead>
              <tbody>
                {alertsQuery.data.map((booking) => (
                  <tr key={booking.test_drive_booking_id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{booking.booking_code}</div>
                      <div style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                        Lead #{booking.lead_id} · Vehicle #{booking.listing_id}
                      </div>
                      <div style={{ display: "flex", gap: "6px", marginTop: "4px", flexWrap: "wrap" }}>
                        {booking.return_overdue ? (
                          <StatusBadge label="Return overdue" tone="overdue" icon="clock" />
                        ) : null}
                        {booking.outcome_unresolved ? (
                          <StatusBadge label="Outcome pending" tone="warning" />
                        ) : null}
                      </div>
                    </td>
                    <td>
                      <StatusBadge
                        label={formatLabel(BOOKING_STATUS_LABELS, booking.booking_status)}
                        tone={BOOKING_TONE[booking.booking_status]}
                      />
                    </td>
                    <td>
                      <StatusBadge
                        label={formatLabel(CONFIRMATION_STATUS_LABELS, booking.customer_confirmation_status)}
                        tone={booking.customer_confirmation_status === "confirmed" ? "success" : "neutral"}
                      />
                    </td>
                    <td style={{ fontSize: "13px", whiteSpace: "nowrap" }}>
                      {formatDateTimeIst(booking.slot_ends_at_utc)}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                        {canHumanLifecycle && booking.booking_status === "scheduled" ? (
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            onClick={() =>
                              setPendingAction({
                                kind: "checkout",
                                bookingId: booking.test_drive_booking_id,
                              })
                            }
                          >
                            Check out
                          </button>
                        ) : null}
                        {canHumanLifecycle && booking.booking_status === "checked_out" ? (
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            onClick={() =>
                              setPendingAction({
                                kind: "return",
                                bookingId: booking.test_drive_booking_id,
                              })
                            }
                          >
                            Mark returned
                          </button>
                        ) : null}
                        {canHumanLifecycle && booking.booking_status === "returned" ? (
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            onClick={() =>
                              setPendingAction({
                                kind: "complete",
                                bookingId: booking.test_drive_booking_id,
                              })
                            }
                          >
                            Complete
                          </button>
                        ) : null}
                        {canLifecycle && booking.booking_status === "scheduled" ? (
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            onClick={() =>
                              setPendingAction({
                                kind: "cancel",
                                bookingId: booking.test_drive_booking_id,
                              })
                            }
                          >
                            Cancel
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <aside className="sticky-drawer" aria-label="Direct booking lifecycle actions">
          <div className="surface-card" style={{ padding: "18px", display: "grid", gap: "10px" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 style={{ margin: 0, font: "600 15px/1.3 var(--font-family-display)" }}>
                Booking Handover Control
              </h2>
              <StatusBadge label="Human only" tone="warning" icon="shield-check" />
            </div>
            <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
              Physical check-out, return, completion, and no-show updates require a human staff member. Full calendar slot listing is not yet exposed on v1.
            </p>
            <label className="field">
              <span>Booking ID</span>
              <input
                className="input"
                type="number"
                min={1}
                placeholder="e.g. 12"
                value={lookupBookingId}
                onChange={(e) => setLookupBookingId(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Buyer confirmation</span>
              <div style={{ display: "flex", gap: "6px" }}>
                <select
                  className="select"
                  value={manualConfirmStatus}
                  onChange={(e) => setManualConfirmStatus(e.target.value as ConfirmationStatus)}
                >
                  <option value="confirmed">Confirmed</option>
                  <option value="declined">Declined</option>
                  <option value="not_recorded">Not confirmed</option>
                </select>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={!validLookupId || !canLifecycle || confirmMutation.isPending}
                  onClick={() => {
                    if (validLookupId) {
                      confirmMutation.mutate({ bookingId: validLookupId, status: manualConfirmStatus });
                    }
                  }}
                >
                  Save
                </button>
              </div>
            </label>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "6px" }}>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={!validLookupId || !canHumanLifecycle}
                onClick={() => validLookupId && setPendingAction({ kind: "checkout", bookingId: validLookupId })}
              >
                Check out
              </button>
              <button
                type="button"
                className="btn btn-sm"
                disabled={!validLookupId || !canHumanLifecycle}
                onClick={() => validLookupId && setPendingAction({ kind: "return", bookingId: validLookupId })}
              >
                Return
              </button>
              <button
                type="button"
                className="btn btn-sm"
                disabled={!validLookupId || !canHumanLifecycle}
                onClick={() => validLookupId && setPendingAction({ kind: "complete", bookingId: validLookupId })}
              >
                Complete
              </button>
              <button
                type="button"
                className="btn btn-sm btn-danger"
                disabled={!validLookupId || !canHumanLifecycle}
                onClick={() => validLookupId && setPendingAction({ kind: "no_show", bookingId: validLookupId })}
              >
                No-show
              </button>
            </div>
          </div>
        </aside>
      </div>

      <ConfirmDialog
        open={slotOpen}
        title="Open new test drive slot"
        description="Creates an appointment window with a turnaround buffer for cleaning and inspection."
        confirmLabel="Create slot"
        isBusy={createSlotMutation.isPending}
        onCancel={() => {
          setSlotOpen(false);
          setSlotError(null);
        }}
        onConfirm={validateAndCreateSlot}
      >
        <form onSubmit={handleSlotFormSubmit} style={{ display: "grid", gap: "10px" }}>
          <ErrorBanner error={slotError} />
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>Branch ID</span>
              <input className="input" type="number" min={1} value={slotLocationId} onChange={(e) => setSlotLocationId(e.target.value)} />
            </label>
            <label className="field">
              <span>Turnaround buffer (mins)</span>
              <input className="input" type="number" min={0} max={120} value={turnaroundMinutes} onChange={(e) => setTurnaroundMinutes(e.target.value)} />
            </label>
          </div>
          <label className="field">
            <span>Starts at (local time)</span>
            <input className="input" type="datetime-local" value={slotStart} onChange={(e) => setSlotStart(e.target.value)} />
          </label>
          <label className="field">
            <span>Ends at (local time)</span>
            <input className="input" type="datetime-local" value={slotEnd} onChange={(e) => setSlotEnd(e.target.value)} />
          </label>
        </form>
      </ConfirmDialog>

      <ConfirmDialog
        open={pendingAction !== null}
        title={
          pendingAction?.kind === "checkout"
            ? `Check out vehicle for booking #${pendingAction.bookingId}?`
            : pendingAction?.kind === "return"
              ? `Mark booking #${pendingAction.bookingId} vehicle returned?`
              : pendingAction?.kind === "complete"
                ? `Complete booking #${pendingAction.bookingId}?`
                : pendingAction?.kind === "no_show"
                  ? `Mark booking #${pendingAction.bookingId} as no-show?`
                  : `Cancel booking #${pendingAction?.bookingId}?`
        }
        description={
          pendingAction?.kind === "checkout"
            ? "The server will lock this vehicle so it cannot be double-booked or sold until returned."
            : pendingAction?.kind === "return"
              ? "Confirms keys are physically back at the showroom."
              : "This updates the booking lifecycle audit trail immediately."
        }
        tone={pendingAction?.kind === "cancel" || pendingAction?.kind === "no_show" ? "danger" : "primary"}
        confirmLabel="Confirm"
        isBusy={lifecycleMutation.isPending}
        onCancel={() => {
          setPendingAction(null);
          setCancelReason("");
          setOutcomeNote("");
        }}
        onConfirm={() => {
          if (!pendingAction) return;
          if (pendingAction.kind === "cancel" && cancelReason.trim().length < 2) {
            setActionError(
              makeClientError({
                status: 422,
                code: "reason_required",
                title: "Cancellation reason required",
                message: "Please provide a brief reason before cancelling a booking.",
              }),
            );
            return;
          }
          lifecycleMutation.mutate(pendingAction);
        }}
      >
        {pendingAction?.kind === "cancel" ? (
          <label className="field">
            <span>Cancellation reason</span>
            <input className="input" value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} placeholder="Customer rescheduled…" />
          </label>
        ) : pendingAction?.kind === "complete" ? (
          <div style={{ display: "grid", gap: "8px" }}>
            <label className="field">
              <span>Outcome</span>
              <select className="select" value={completionOutcome} onChange={(e) => setCompletionOutcome(e.target.value)}>
                <option value="interested">Interested</option>
                <option value="negotiation">Ready to negotiate</option>
                <option value="follow_up">Needs follow-up</option>
                <option value="not_interested">Not interested</option>
              </select>
            </label>
            <label className="field">
              <span>Note (optional)</span>
              <textarea className="textarea" rows={2} value={outcomeNote} onChange={(e) => setOutcomeNote(e.target.value)} />
            </label>
          </div>
        ) : null}
      </ConfirmDialog>
    </section>
  );
}
