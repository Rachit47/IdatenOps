import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { VehicleSilhouette } from "@/components/icons/VehicleSilhouette";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { customerPortalApi } from "@/lib/api/endpoints/customerPortalApi";
import { asClientError, makeClientError } from "@/lib/api/errorMapper";
import { formatInr, formatKilometres } from "@/lib/formatters/currency";
import { formatDateTimeIst } from "@/lib/formatters/datetime";
import {
  COMM_CHANNEL_LABELS,
  CONTACT_PERMISSION_LABELS,
  formatLabel,
  INSPECTION_STATUS_LABELS,
  LEAD_STAGE_LABELS,
  LISTING_STATUS_LABELS,
} from "@/lib/formatters/labels";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import type { PublicVehicleRecord, SupportConversation, SupportMessage } from "@/types/customerPortal";

type PortalTab = "browse" | "enquiries" | "notifications" | "support" | "preferences";

export function CustomerPortalPage(): ReactNode {
  const queryClient = useQueryClient();
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const [tab, setTab] = useState<PortalTab>("browse");
  const [makeFilter, setMakeFilter] = useState("");
  const [bodyFilter, setBodyFilter] = useState("");
  const [compareIds, setCompareIds] = useState<number[]>([]);
  const [comparedVehicles, setComparedVehicles] = useState<PublicVehicleRecord[] | null>(null);
  const [enquiryTarget, setEnquiryTarget] = useState<PublicVehicleRecord | null>(null);
  const [enquiryMessage, setEnquiryMessage] = useState("");
  const [actionError, setActionError] = useState<AppClientError | null>(null);

  // Support conversation state
  const [supportSubject, setSupportSubject] = useState("");
  const [supportBody, setSupportBody] = useState("");
  const [activeConv, setActiveConv] = useState<SupportConversation | null>(null);
  const [convMessages, setConvMessages] = useState<SupportMessage[]>([]);
  const [replyText, setReplyText] = useState("");

  // Preferences state
  const [prefChannel, setPrefChannel] = useState<
    "whatsapp_business" | "email" | "sms" | "in_app" | "unknown"
  >("whatsapp_business");
  const [prefConsent, setPrefConsent] = useState<"permitted" | "unknown" | "do_not_contact">(
    "permitted",
  );

  const profileQuery = useQuery({
    queryKey: ["portal", "profile"],
    queryFn: () => customerPortalApi.getProfile(),
  });

  const vehiclesQuery = useQuery({
    queryKey: ["portal", "vehicles", { makeFilter, bodyFilter }],
    queryFn: () =>
      customerPortalApi.browseVehicles({
        make: makeFilter || undefined,
        body_type: bodyFilter || undefined,
      }),
    enabled: tab === "browse",
  });

  const enquiriesQuery = useQuery({
    queryKey: ["portal", "enquiries"],
    queryFn: () => customerPortalApi.listMyEnquiries(),
    enabled: tab === "enquiries",
  });

  const notificationsQuery = useQuery({
    queryKey: ["portal", "notifications"],
    queryFn: () => customerPortalApi.listMyNotifications(),
    enabled: tab === "notifications",
  });

  const compareMutation = useMutation({
    mutationFn: () => customerPortalApi.compareVehicles(compareIds),
    onSuccess: (items) => {
      setActionError(null);
      setComparedVehicles(items);
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const enquiryMutation = useMutation({
    mutationFn: () => {
      if (!enquiryTarget) throw new Error("No vehicle selected.");
      if (enquiryMessage.trim().length < 5) {
        throw makeClientError({
          status: 422,
          code: "validation_error",
          title: "Add a short message",
          message: "Please write at least 5 characters so our showroom team can help you.",
        });
      }
      return customerPortalApi.submitEnquiry({
        location_id: enquiryTarget.location_id,
        listing_id: enquiryTarget.listing_id,
        message: enquiryMessage.trim(),
      });
    },
    onSuccess: (res) => {
      setEnquiryTarget(null);
      setEnquiryMessage("");
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["portal", "enquiries"] });
      pushToast({
        title: "Enquiry received",
        description: `Reference ${res.lead_code}. Our showroom team will follow up shortly.`,
        tone: "success",
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const startSupportMutation = useMutation({
    mutationFn: () =>
      customerPortalApi.startSupportConversation({
        subject: supportSubject.trim(),
        body: supportBody.trim(),
      }),
    onSuccess: ({ conversation, message }) => {
      setActiveConv(conversation);
      setConvMessages([message]);
      setSupportSubject("");
      setSupportBody("");
      setActionError(null);
      pushToast({ title: "Support conversation started", tone: "success" });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const replySupportMutation = useMutation({
    mutationFn: () => {
      if (!activeConv) throw new Error("No conversation.");
      return customerPortalApi.replySupport(activeConv.conversation_id, replyText.trim());
    },
    onSuccess: (msg) => {
      setConvMessages((prev) => [...prev, msg]);
      setReplyText("");
      setActionError(null);
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const escalateMutation = useMutation({
    mutationFn: () => {
      if (!activeConv) throw new Error("No conversation.");
      return customerPortalApi.escalateSupport(activeConv.conversation_id);
    },
    onSuccess: (conv) => {
      setActiveConv(conv);
      setActionError(null);
      pushToast({
        title: "Escalated to dealership manager",
        description: "A human specialist will respond soon.",
        tone: "info",
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const prefsMutation = useMutation({
    mutationFn: () =>
      customerPortalApi.updatePreferences({
        preferred_contact_channel: prefChannel,
        contact_permission: prefConsent,
      }),
    onSuccess: () => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["portal", "profile"] });
      pushToast({ title: "Contact preferences saved", tone: "success" });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const toggleCompare = (listingId: number): void => {
    setCompareIds((prev) => {
      if (prev.includes(listingId)) return prev.filter((id) => id !== listingId);
      if (prev.length >= 4) return prev;
      return [...prev, listingId];
    });
  };

  const handleStartSupport = (event: FormEvent): void => {
    event.preventDefault();
    if (!supportSubject.trim() || !supportBody.trim()) return;
    startSupportMutation.mutate();
  };

  return (
    <section aria-labelledby="portal-heading">
      <div className="page-header">
        <div>
          <h1 id="portal-heading">Your Showroom Portal</h1>
          <p>
            Browse inspected vehicles, compare up to four models, track your enquiries, and manage contact consent.
          </p>
        </div>
        {profileQuery.data ? (
          <StatusBadge
            label={formatLabel(CONTACT_PERMISSION_LABELS, profileQuery.data.contact_permission)}
            tone={profileQuery.data.contact_permission === "permitted" ? "success" : "warning"}
          />
        ) : null}
      </div>

      <div
        role="tablist"
        aria-label="Customer portal sections"
        style={{ display: "flex", gap: "8px", flexWrap: "wrap", marginBottom: "16px" }}
      >
        {(
          [
            ["browse", "Browse Vehicles"],
            ["enquiries", "My Enquiries"],
            ["notifications", "Notifications"],
            ["support", "Support"],
            ["preferences", "Preferences"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            role="tab"
            type="button"
            aria-selected={tab === key}
            className={tab === key ? "btn btn-sm btn-primary" : "btn btn-sm"}
            onClick={() => {
              setTab(key);
              setActionError(null);
            }}
          >
            {label}
          </button>
        ))}
      </div>

      <ErrorBanner error={actionError} />

      {tab === "browse" ? (
        <div style={{ display: "grid", gap: "16px", marginTop: actionError ? "16px" : 0 }}>
          <div className="filter-bar" style={{ marginBottom: 0 }}>
            <input
              className="input"
              style={{ flex: "1 1 200px" }}
              placeholder="Search make (e.g. Hyundai, Honda)…"
              aria-label="Search vehicle make"
              value={makeFilter}
              onChange={(e) => setMakeFilter(e.target.value)}
            />
            <select
              className="select"
              style={{ width: "auto", minWidth: "150px" }}
              aria-label="Filter body type"
              value={bodyFilter}
              onChange={(e) => setBodyFilter(e.target.value)}
            >
              <option value="">All body types</option>
              <option value="suv">SUV</option>
              <option value="sedan">Sedan</option>
              <option value="hatchback">Hatchback</option>
              <option value="mpv">MPV</option>
              <option value="ev">EV</option>
            </select>
            {compareIds.length >= 2 ? (
              <button
                type="button"
                className="btn btn-agent btn-sm"
                disabled={compareMutation.isPending}
                onClick={() => compareMutation.mutate()}
              >
                Compare {compareIds.length} cars
              </button>
            ) : null}
          </div>

          {comparedVehicles ? (
            <div className="table-card" style={{ padding: "16px", display: "grid", gap: "10px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>Side-by-side comparison</strong>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setComparedVehicles(null)}
                >
                  Close
                </button>
              </div>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Vehicle</th>
                    <th>Price</th>
                    <th>Odometer</th>
                    <th>Fuel / Gearbox</th>
                    <th>Test drive</th>
                  </tr>
                </thead>
                <tbody>
                  {comparedVehicles.map((car) => (
                    <tr key={car.listing_id}>
                      <td style={{ fontWeight: 600 }}>
                        {car.make} {car.model_name} {car.variant}
                      </td>
                      <td>{formatInr(car.asking_price)}</td>
                      <td>{formatKilometres(car.odometer_km)}</td>
                      <td>
                        {car.fuel_type ? formatLabel({}, car.fuel_type) : "—"} ·{" "}
                        {car.transmission ? formatLabel({}, car.transmission) : "—"}
                      </td>
                      <td>
                        <StatusBadge
                          label={car.is_test_drive_ready ? "Ready" : "Unavailable"}
                          tone={car.is_test_drive_ready ? "success" : "neutral"}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          {vehiclesQuery.isLoading ? (
            <div className="surface-card" style={{ padding: "16px" }}>
              <SkeletonTable rows={4} columns={4} />
            </div>
          ) : vehiclesQuery.isError ? (
            <ErrorBanner error={asClientError(vehiclesQuery.error)} onRetry={() => void vehiclesQuery.refetch()} />
          ) : !vehiclesQuery.data || vehiclesQuery.data.length === 0 ? (
            <EmptyState
              icon="car"
              title="No published vehicles match"
              description="Try clearing your search filters to view available showroom cars."
            />
          ) : (
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))",
                gap: "16px",
              }}
            >
              {vehiclesQuery.data.map((car) => {
                const isCompared = compareIds.includes(car.listing_id);
                return (
                  <article
                    key={car.listing_id}
                    className="surface-card"
                    style={{ padding: "16px", display: "grid", gap: "10px" }}
                  >
                    <div style={{ maxWidth: "200px" }}>
                      <VehicleSilhouette bodyType={car.body_type} />
                    </div>
                    <div>
                      <h2 style={{ margin: 0, font: "700 17px/1.25 var(--font-family-display)" }}>
                        {car.make} {car.model_name}
                      </h2>
                      <p style={{ margin: "2px 0 0", fontSize: "13px", color: "var(--color-text-secondary)" }}>
                        {car.variant || "Standard"} · {car.registration_year} · {formatKilometres(car.odometer_km)}
                      </p>
                    </div>
                    <strong style={{ fontSize: "18px", fontVariantNumeric: "tabular-nums" }}>
                      {formatInr(car.asking_price)}
                    </strong>
                    <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                      <StatusBadge
                        label={formatLabel(INSPECTION_STATUS_LABELS, car.inspection_status)}
                        tone={car.inspection_status === "passed" ? "success" : "warning"}
                      />
                      <StatusBadge
                        label={formatLabel(LISTING_STATUS_LABELS, car.listing_status)}
                        tone={car.listing_status === "available" ? "success" : "neutral"}
                      />
                    </div>
                    <div style={{ display: "flex", gap: "8px", marginTop: "4px" }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-primary"
                        style={{ flex: 1 }}
                        onClick={() => setEnquiryTarget(car)}
                      >
                        Enquire
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => toggleCompare(car.listing_id)}
                      >
                        {isCompared ? "Selected" : "Compare"}
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}

          <div className="alert-banner alert-banner-info" style={{ fontSize: "13px" }}>
            <span>
              Saved shortlist, document upload, and direct self-service test-drive booking routes are not yet exposed on <span className="mono">/api/v1/customer/*</span>. Use <strong>Enquire</strong> above to request a test drive directly with the showroom.
            </span>
          </div>
        </div>
      ) : null}

      {tab === "enquiries" ? (
        <div className="table-card">
          {enquiriesQuery.isLoading ? (
            <div style={{ padding: "16px" }}>
              <SkeletonTable rows={3} columns={3} />
            </div>
          ) : enquiriesQuery.isError ? (
            <div style={{ padding: "16px" }}>
              <ErrorBanner error={asClientError(enquiriesQuery.error)} onRetry={() => void enquiriesQuery.refetch()} />
            </div>
          ) : !enquiriesQuery.data || enquiriesQuery.data.length === 0 ? (
            <div style={{ padding: "24px" }}>
              <EmptyState
                icon="portal"
                title="No enquiries yet"
                description="Browse vehicles and send an enquiry whenever you are ready."
              />
            </div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Reference</th>
                  <th>Status</th>
                  <th>Submitted (IST)</th>
                </tr>
              </thead>
              <tbody>
                {enquiriesQuery.data.map((item, idx) => (
                  <tr key={String(item.lead_id ?? idx)}>
                    <td style={{ fontWeight: 600 }}>{String(item.lead_code ?? `Enquiry #${idx + 1}`)}</td>
                    <td>
                      <StatusBadge
                        label={formatLabel(LEAD_STAGE_LABELS, typeof item.stage === "string" ? item.stage : "new")}
                        tone="info"
                      />
                    </td>
                    <td style={{ fontSize: "13px" }}>
                      {formatDateTimeIst(typeof item.created_at_utc === "string" ? item.created_at_utc : null)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : null}

      {tab === "notifications" ? (
        <div className="surface-card" style={{ padding: "20px", display: "grid", gap: "10px" }}>
          {notificationsQuery.isLoading ? (
            <SkeletonTable rows={3} columns={2} />
          ) : !notificationsQuery.data || notificationsQuery.data.length === 0 ? (
            <EmptyState
              icon="bell"
              title="You're all caught up"
              description="Updates on your enquiries and test drives will appear here."
            />
          ) : (
            notificationsQuery.data.map((note) => (
              <div
                key={note.notification_id}
                style={{
                  border: "1px solid var(--color-border-subtle)",
                  borderRadius: "var(--radius-md)",
                  padding: "12px",
                  background: note.is_read ? "var(--color-bg-surface)" : "var(--color-status-info-tint)",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", gap: "8px", flexWrap: "wrap" }}>
                  <strong>{note.title}</strong>
                  <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                    {formatDateTimeIst(note.created_at_utc)}
                  </span>
                </div>
                <p style={{ margin: "4px 0 0", fontSize: "14px" }}>{note.body}</p>
              </div>
            ))
          )}
        </div>
      ) : null}

      {tab === "support" ? (
        <div className="review-split">
          <div className="surface-card" style={{ padding: "20px", display: "grid", gap: "12px" }}>
            <h2 style={{ margin: 0, font: "600 17px/1.3 var(--font-family-display)" }}>
              {activeConv ? activeConv.subject : "Start a Support Request"}
            </h2>
            {!activeConv ? (
              <form onSubmit={handleStartSupport} style={{ display: "grid", gap: "10px" }}>
                <label className="field">
                  <span>Subject</span>
                  <input
                    className="input"
                    required
                    minLength={2}
                    placeholder="Question about financing or test drive timing"
                    value={supportSubject}
                    onChange={(e) => setSupportSubject(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>Message</span>
                  <textarea
                    className="textarea"
                    rows={3}
                    required
                    minLength={2}
                    value={supportBody}
                    onChange={(e) => setSupportBody(e.target.value)}
                  />
                </label>
                <button type="submit" className="btn btn-primary" disabled={startSupportMutation.isPending}>
                  Send message
                </button>
              </form>
            ) : (
              <>
                <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
                  <StatusBadge label={formatLabel({}, activeConv.status)} tone="info" />
                  {activeConv.escalated_to_admin ? (
                    <StatusBadge label="Escalated to manager" tone="warning" />
                  ) : (
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={escalateMutation.isPending}
                      onClick={() => escalateMutation.mutate()}
                    >
                      Ask for human manager
                    </button>
                  )}
                </div>
                <div style={{ display: "grid", gap: "8px" }}>
                  {convMessages.map((msg) => (
                    <div
                      key={msg.message_id}
                      style={{
                        background: "var(--color-bg-canvas)",
                        borderRadius: "var(--radius-md)",
                        padding: "10px 12px",
                      }}
                    >
                      <p style={{ margin: 0, fontSize: "14px" }}>{msg.body_text}</p>
                      <span style={{ fontSize: "11px", color: "var(--color-text-secondary)" }}>
                        {formatLabel({}, msg.sender_type)} · {formatDateTimeIst(msg.created_at_utc)}
                      </span>
                    </div>
                  ))}
                </div>
                <div style={{ display: "flex", gap: "8px" }}>
                  <input
                    className="input"
                    placeholder="Write a reply…"
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={!replyText.trim() || replySupportMutation.isPending}
                    onClick={() => replySupportMutation.mutate()}
                  >
                    <Icon name="send" size={14} />
                    Reply
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      ) : null}

      {tab === "preferences" ? (
        <div className="surface-card" style={{ padding: "20px", maxWidth: "520px", display: "grid", gap: "14px" }}>
          <h2 style={{ margin: 0, font: "600 17px/1.3 var(--font-family-display)" }}>
            Contact Preferences & Consent
          </h2>
          {profileQuery.data ? (
            <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
              Currently: {formatLabel(COMM_CHANNEL_LABELS, profileQuery.data.preferred_contact_channel)} ·{" "}
              {formatLabel(CONTACT_PERMISSION_LABELS, profileQuery.data.contact_permission)}
            </p>
          ) : null}
          <label className="field">
            <span>Preferred channel</span>
            <select
              className="select"
              value={prefChannel}
              onChange={(e) =>
                setPrefChannel(
                  e.target.value as "whatsapp_business" | "email" | "sms" | "in_app" | "unknown",
                )
              }
            >
              <option value="whatsapp_business">WhatsApp Business</option>
              <option value="email">Email</option>
              <option value="sms">SMS</option>
              <option value="in_app">In-app</option>
            </select>
          </label>
          <label className="field">
            <span>Contact permission</span>
            <select
              className="select"
              value={prefConsent}
              onChange={(e) =>
                setPrefConsent(e.target.value as "permitted" | "unknown" | "do_not_contact")
              }
            >
              <option value="permitted">Allow dealership updates</option>
              <option value="do_not_contact">Do not contact me</option>
            </select>
          </label>
          <button
            type="button"
            className="btn btn-primary"
            disabled={prefsMutation.isPending}
            onClick={() => prefsMutation.mutate()}
          >
            {prefsMutation.isPending ? "Saving…" : "Save preferences"}
          </button>
        </div>
      ) : null}

      <ConfirmDialog
        open={enquiryTarget !== null}
        title={
          enquiryTarget
            ? `Enquire about ${enquiryTarget.make} ${enquiryTarget.model_name}`
            : "Send enquiry"
        }
        description="Share preferred test-drive timing or questions. Only your showroom team sees this enquiry."
        confirmLabel="Send enquiry"
        isBusy={enquiryMutation.isPending}
        onCancel={() => {
          setEnquiryTarget(null);
          setEnquiryMessage("");
        }}
        onConfirm={() => enquiryMutation.mutate()}
      >
        <label className="field">
          <span>Your message</span>
          <textarea
            className="textarea"
            rows={3}
            placeholder="I would like to schedule a test drive this Saturday morning."
            value={enquiryMessage}
            onChange={(e) => setEnquiryMessage(e.target.value)}
          />
        </label>
      </ConfirmDialog>
    </section>
  );
}
