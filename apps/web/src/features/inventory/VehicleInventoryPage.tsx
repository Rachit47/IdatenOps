import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Icon } from "@/components/icons/Icon";
import { VehicleSilhouette } from "@/components/icons/VehicleSilhouette";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { SkeletonTable } from "@/components/ui/SkeletonTable";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { inventoryApi } from "@/lib/api/endpoints/inventoryApi";
import { asClientError, makeClientError } from "@/lib/api/errorMapper";
import { formatInr, formatKilometres } from "@/lib/formatters/currency";
import {
  formatLabel,
  INSPECTION_STATUS_LABELS,
  LISTING_STATUS_LABELS,
} from "@/lib/formatters/labels";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import {
  ALLOWED_LISTING_TRANSITIONS,
  type InspectionStatus,
  type ListingStatus,
  type VehicleListingRecord,
} from "@/types/operations";

const LISTING_TONE: Record<ListingStatus, BadgeTone> = {
  available: "success",
  reserved: "warning",
  checked_out: "checkedout",
  sold: "neutral",
  withdrawn: "neutral",
};

const INSPECTION_TONE: Record<InspectionStatus, BadgeTone> = {
  not_started: "neutral",
  in_progress: "warning",
  needs_review: "warning",
  passed: "success",
  failed: "danger",
};

const ALL_LISTING_STATUSES: ListingStatus[] = [
  "available",
  "reserved",
  "checked_out",
  "sold",
  "withdrawn",
];

const ALL_INSPECTION_STATUSES: InspectionStatus[] = [
  "not_started",
  "in_progress",
  "needs_review",
  "passed",
  "failed",
];

export function VehicleInventoryPage(): ReactNode {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const selectedLocationId = useWorkspaceUiStore((s) => s.selectedLocationId);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const makeFilter = searchParams.get("q") ?? "";
  const bodyFilter = searchParams.get("body") ?? "";
  const statusFilter = (searchParams.get("status") ?? "") as ListingStatus | "";
  const inspectionFilter = (searchParams.get("inspection") ?? "") as InspectionStatus | "";
  const selectedParamId = Number(searchParams.get("selected") ?? "0") || null;
  const page = Math.max(1, Number(searchParams.get("page") ?? "1") || 1);

  const [selectedListing, setSelectedListing] = useState<VehicleListingRecord | null>(null);
  const [actionError, setActionError] = useState<AppClientError | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [stockNumber, setStockNumber] = useState("");
  const [make, setMake] = useState("");
  const [modelName, setModelName] = useState("");
  const [variant, setVariant] = useState("");
  const [bodyType, setBodyType] = useState("suv");
  const [fuelType, setFuelType] = useState("petrol");
  const [transmission, setTransmission] = useState("automatic");
  const [regYear, setRegYear] = useState(String(new Date().getFullYear()));
  const [odometerKm, setOdometerKm] = useState("0");
  const [askingPrice, setAskingPrice] = useState("");
  const [locationIdInput, setLocationIdInput] = useState(String(selectedLocationId ?? 1));
  const [publicSummary, setPublicSummary] = useState("");
  const [createError, setCreateError] = useState<AppClientError | null>(null);

  const canWrite = hasPermission("inventory.write");

  const updateParams = (updates: Record<string, string | null>): void => {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(updates)) {
      if (value === null || value === "") next.delete(key);
      else next.set(key, value);
    }
    setSearchParams(next, { replace: true });
  };

  const listingsQuery = useQuery({
    queryKey: [
      "inventory",
      "listings",
      { selectedLocationId, makeFilter, bodyFilter, statusFilter, inspectionFilter, page },
    ],
    queryFn: () =>
      inventoryApi.listListings({
        location_id: selectedLocationId,
        make: makeFilter || undefined,
        body_type: bodyFilter || undefined,
        listing_status: statusFilter,
        inspection_status: inspectionFilter,
        page,
        page_size: 25,
      }),
  });

  const activeListing =
    selectedListing ??
    listingsQuery.data?.items.find((item) => item.listing_id === selectedParamId) ??
    null;

  const alternativesQuery = useQuery({
    queryKey: ["inventory", "alternatives", activeListing?.listing_id, activeListing?.body_type],
    queryFn: () =>
      inventoryApi.findAlternatives({
        exclude_listing_id: activeListing?.listing_id,
        body_type: activeListing?.body_type ?? undefined,
        limit: 4,
      }),
    enabled: Boolean(activeListing),
  });

  const statusMutation = useMutation({
    mutationFn: ({ listingId, status }: { listingId: number; status: ListingStatus }) =>
      inventoryApi.updateListingStatus(listingId, status),
    onSuccess: (updated) => {
      setActionError(null);
      setSelectedListing(updated);
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      pushToast({
        title: `${updated.stock_number} marked ${formatLabel(LISTING_STATUS_LABELS, updated.listing_status).toLowerCase()}`,
        tone: "success",
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const inspectionMutation = useMutation({
    mutationFn: ({ listingId, status }: { listingId: number; status: InspectionStatus }) =>
      inventoryApi.updateInspectionStatus(listingId, status),
    onSuccess: (updated) => {
      setActionError(null);
      setSelectedListing(updated);
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      pushToast({
        title: `Inspection updated to ${formatLabel(INSPECTION_STATUS_LABELS, updated.inspection_status)}`,
        tone: "success",
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const publishMutation = useMutation({
    mutationFn: ({ listingId, isPublished }: { listingId: number; isPublished: boolean }) =>
      inventoryApi.updatePublicationStatus(listingId, isPublished),
    onSuccess: (updated) => {
      setActionError(null);
      setSelectedListing(updated);
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      pushToast({
        title: updated.is_published
          ? `${updated.stock_number} published to buyer portal`
          : `${updated.stock_number} moved back to draft`,
        tone: "success",
      });
    },
    onError: (err) => setActionError(asClientError(err)),
  });

  const resetCreateModal = (): void => {
    setCreateOpen(false);
    setStockNumber("");
    setMake("");
    setModelName("");
    setVariant("");
    setAskingPrice("");
    setOdometerKm("0");
    setPublicSummary("");
    setCreateError(null);
  };

  const createDraftMutation = useMutation({
    mutationFn: async () => {
      const modelRes = await inventoryApi.createModel({
        make: make.trim(),
        model_name: modelName.trim(),
        variant: variant.trim(),
        model_year: Number(regYear),
        fuel_type: fuelType,
        transmission,
        body_type: bodyType,
      });
      // Always created draft-first (is_published: false) until inspection passes.
      return inventoryApi.createListing({
        stock_number: stockNumber.trim(),
        location_id: Number(locationIdInput) || 1,
        vehicle_model_id: modelRes.vehicle_model_id,
        registration_year: Number(regYear),
        odometer_km: Math.max(0, Number(odometerKm) || 0),
        asking_price: Number(askingPrice),
        inspection_status: "not_started",
        is_published: false,
        public_summary: publicSummary.trim() || null,
      });
    },
    onSuccess: (created) => {
      setCreateError(null);
      setSelectedListing(created);
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      pushToast({
        title: "Draft vehicle added",
        description: `${created.stock_number} saved as draft until inspection is completed.`,
        tone: "success",
      });
      resetCreateModal();
    },
    onError: (err) => setCreateError(asClientError(err)),
  });

  const validateAndCreateDraft = (): void => {
    setCreateError(null);
    const priceNum = Number(askingPrice);
    if (!stockNumber.trim() || !make.trim() || !modelName.trim()) {
      setCreateError(
        makeClientError({
          status: 422,
          code: "validation_error",
          title: "Missing vehicle details",
          message: "Enter stock number, make, and model name to create a draft listing.",
        }),
      );
      return;
    }
    if (!Number.isFinite(priceNum) || priceNum <= 0) {
      setCreateError(
        makeClientError({
          status: 422,
          code: "invalid_price",
          title: "Check asking price",
          message: "Asking price must be a positive number in INR.",
        }),
      );
      return;
    }
    createDraftMutation.mutate();
  };

  const handleCreateFormSubmit = (event: FormEvent): void => {
    event.preventDefault();
    validateAndCreateDraft();
  };

  const totalItems = listingsQuery.data?.total ?? 0;
  const pageSize = listingsQuery.data?.page_size ?? 25;
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));

  return (
    <section aria-labelledby="inventory-heading">
      <div className="page-header">
        <div>
          <h1 id="inventory-heading">Vehicle Inventory</h1>
          <p>
            Manage dealership stock, inspection gates, and availability. Checked-out cars cannot be sold or withdrawn until returned.
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn" onClick={() => void listingsQuery.refetch()}>
            <Icon name="refresh" size={16} />
            Refresh
          </button>
          {canWrite ? (
            <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
              <Icon name="plus" size={16} />
              Add draft vehicle
            </button>
          ) : null}
        </div>
      </div>

      <div className="filter-bar" role="search" aria-label="Filter vehicles">
        <label className="field" style={{ flex: "1 1 200px" }}>
          <span className="visually-hidden">Filter by make</span>
          <input
            className="input"
            type="search"
            placeholder="Filter by make (e.g. Hyundai, Tata)…"
            value={makeFilter}
            onChange={(e) => updateParams({ q: e.target.value, page: "1" })}
          />
        </label>
        <select
          className="select"
          style={{ width: "auto", minWidth: "145px" }}
          aria-label="Filter by body type"
          value={bodyFilter}
          onChange={(e) => updateParams({ body: e.target.value, page: "1" })}
        >
          <option value="">All body types</option>
          <option value="suv">SUV</option>
          <option value="sedan">Sedan</option>
          <option value="hatchback">Hatchback</option>
          <option value="mpv">MPV</option>
          <option value="ev">EV</option>
        </select>
        <select
          className="select"
          style={{ width: "auto", minWidth: "165px" }}
          aria-label="Filter by listing status"
          value={statusFilter}
          onChange={(e) => updateParams({ status: e.target.value, page: "1" })}
        >
          <option value="">All availability</option>
          {ALL_LISTING_STATUSES.map((st) => (
            <option key={st} value={st}>
              {formatLabel(LISTING_STATUS_LABELS, st)}
            </option>
          ))}
        </select>
        <select
          className="select"
          style={{ width: "auto", minWidth: "165px" }}
          aria-label="Filter by inspection status"
          value={inspectionFilter}
          onChange={(e) => updateParams({ inspection: e.target.value, page: "1" })}
        >
          <option value="">All inspections</option>
          {ALL_INSPECTION_STATUSES.map((st) => (
            <option key={st} value={st}>
              {formatLabel(INSPECTION_STATUS_LABELS, st)}
            </option>
          ))}
        </select>
      </div>

      <ErrorBanner error={actionError} />
      {listingsQuery.isError ? (
        <div style={{ marginTop: "12px" }}>
          <ErrorBanner
            error={asClientError(listingsQuery.error)}
            onRetry={() => void listingsQuery.refetch()}
          />
        </div>
      ) : null}

      <div className="review-split" style={{ marginTop: actionError || listingsQuery.isError ? "16px" : 0 }}>
        <div className="table-card">
          {listingsQuery.isLoading ? (
            <div style={{ padding: "16px" }}>
              <SkeletonTable rows={6} columns={5} />
            </div>
          ) : !listingsQuery.data || listingsQuery.data.items.length === 0 ? (
            <div style={{ padding: "24px" }}>
              <EmptyState
                icon="car"
                title="No vehicles match"
                description="Broaden your filters or add a new draft listing."
              />
            </div>
          ) : (
            <>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Vehicle</th>
                    <th>Price</th>
                    <th>Odometer</th>
                    <th>Inspection</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {listingsQuery.data.items.map((item) => {
                    const isSelected = activeListing?.listing_id === item.listing_id;
                    return (
                      <tr
                        key={item.listing_id}
                        className={isSelected ? "is-highlighted" : undefined}
                        style={{ cursor: "pointer" }}
                        onClick={() => {
                          setSelectedListing(item);
                          setActionError(null);
                          updateParams({ selected: String(item.listing_id) });
                        }}
                      >
                        <td>
                          <div style={{ fontWeight: 600 }}>
                            {item.make} {item.model_name}{" "}
                            {item.variant ? <span style={{ fontWeight: 400 }}>{item.variant}</span> : null}
                          </div>
                          <div style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                            {item.stock_number} · {item.registration_year}
                            {!item.is_published ? " · Draft" : ""}
                          </div>
                        </td>
                        <td style={{ fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>
                          {formatInr(item.asking_price)}
                        </td>
                        <td style={{ whiteSpace: "nowrap" }}>{formatKilometres(item.odometer_km)}</td>
                        <td>
                          <StatusBadge
                            label={formatLabel(INSPECTION_STATUS_LABELS, item.inspection_status)}
                            tone={INSPECTION_TONE[item.inspection_status]}
                          />
                        </td>
                        <td>
                          <StatusBadge
                            label={formatLabel(LISTING_STATUS_LABELS, item.listing_status)}
                            tone={LISTING_TONE[item.listing_status]}
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="pagination-bar">
                <span>
                  Showing {listingsQuery.data.items.length} of {totalItems} vehicles · Page {page} of {totalPages}
                </span>
                <div style={{ display: "flex", gap: "8px" }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={page <= 1}
                    onClick={() => updateParams({ page: String(page - 1) })}
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={page >= totalPages}
                    onClick={() => updateParams({ page: String(page + 1) })}
                  >
                    Next
                  </button>
                </div>
              </div>
            </>
          )}
        </div>

        <aside className="sticky-drawer" aria-label="Selected vehicle details">
          {!activeListing ? (
            <div className="surface-card" style={{ padding: "20px" }}>
              <EmptyState
                icon="car"
                title="Select a vehicle"
                description="Choose a row to inspect details, update inspection readiness, or find similar stock."
              />
            </div>
          ) : (
            <>
              <div className="surface-card" style={{ padding: "20px", display: "grid", gap: "12px" }}>
                <div style={{ maxWidth: "220px" }}>
                  <VehicleSilhouette
                    bodyType={activeListing.body_type}
                    label={`${activeListing.make} ${activeListing.model_name}`}
                  />
                </div>
                <div>
                  <h2 style={{ margin: 0, font: "700 18px/1.25 var(--font-family-display)" }}>
                    {activeListing.make} {activeListing.model_name}
                  </h2>
                  <p style={{ margin: "2px 0 0", fontSize: "13px", color: "var(--color-text-secondary)" }}>
                    {activeListing.stock_number} · Branch #{activeListing.location_id} ·{" "}
                    {activeListing.is_published ? "Published to portal" : "Draft — hidden from buyers"}
                  </p>
                </div>
                <dl className="detail-kv-grid">
                  <div>
                    <dt>Asking price</dt>
                    <dd>{formatInr(activeListing.asking_price)}</dd>
                  </div>
                  <div>
                    <dt>Odometer</dt>
                    <dd>{formatKilometres(activeListing.odometer_km)}</dd>
                  </div>
                  <div>
                    <dt>Fuel / Gearbox</dt>
                    <dd>
                      {activeListing.fuel_type ? formatLabel({}, activeListing.fuel_type) : "—"} ·{" "}
                      {activeListing.transmission ? formatLabel({}, activeListing.transmission) : "—"}
                    </dd>
                  </div>
                  <div>
                    <dt>Condition grade</dt>
                    <dd>{formatLabel({}, activeListing.condition_grade)}</dd>
                  </div>
                </dl>

                {canWrite ? (
                  <div style={{ display: "grid", gap: "10px", borderTop: "1px solid var(--color-border-subtle)", paddingTop: "12px" }}>
                    <label className="field">
                      <span>Inspection status</span>
                      <select
                        className="select"
                        value={activeListing.inspection_status}
                        disabled={inspectionMutation.isPending}
                        onChange={(e) =>
                          inspectionMutation.mutate({
                            listingId: activeListing.listing_id,
                            status: e.target.value as InspectionStatus,
                          })
                        }
                      >
                        {ALL_INSPECTION_STATUSES.map((st) => (
                          <option key={st} value={st}>
                            {formatLabel(INSPECTION_STATUS_LABELS, st)}
                          </option>
                        ))}
                      </select>
                    </label>

                    <div style={{ display: "grid", gap: "6px" }}>
                      <span style={{ fontSize: "13px", fontWeight: 600 }}>Buyer portal visibility</span>
                      {activeListing.is_published ? (
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={publishMutation.isPending}
                          onClick={() =>
                            publishMutation.mutate({
                              listingId: activeListing.listing_id,
                              isPublished: false,
                            })
                          }
                        >
                          Unpublish (move to draft)
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={
                              publishMutation.isPending ||
                              activeListing.listing_status !== "available" ||
                              activeListing.inspection_status !== "passed"
                            }
                            onClick={() =>
                              publishMutation.mutate({
                                listingId: activeListing.listing_id,
                                isPublished: true,
                              })
                            }
                          >
                            Publish to buyer portal
                          </button>
                          {activeListing.listing_status !== "available" ||
                          activeListing.inspection_status !== "passed" ? (
                            <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                              Set status to Available and inspection to Passed to publish this vehicle.
                            </span>
                          ) : null}
                        </>
                      )}
                    </div>

                    {activeListing.listing_status === "checked_out" ? (
                      <div className="alert-banner alert-banner-warning" style={{ fontSize: "13px" }}>
                        <span>
                          This vehicle is currently out on a test drive. Return it on the Test Drive Schedule before changing availability.
                        </span>
                      </div>
                    ) : ALLOWED_LISTING_TRANSITIONS[activeListing.listing_status].length > 0 ? (
                      <div style={{ display: "grid", gap: "6px" }}>
                        <span style={{ fontSize: "13px", fontWeight: 600 }}>Change availability</span>
                        <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                          {ALLOWED_LISTING_TRANSITIONS[activeListing.listing_status].map((nextStatus) => (
                            <button
                              key={nextStatus}
                              type="button"
                              className={nextStatus === "sold" ? "btn btn-sm btn-danger" : "btn btn-sm"}
                              disabled={statusMutation.isPending}
                              onClick={() =>
                                statusMutation.mutate({
                                  listingId: activeListing.listing_id,
                                  status: nextStatus,
                                })
                              }
                            >
                              Mark {formatLabel(LISTING_STATUS_LABELS, nextStatus)}
                            </button>
                          ))}
                        </div>
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>

              {alternativesQuery.data && alternativesQuery.data.length > 0 ? (
                <div className="surface-card" style={{ padding: "16px", display: "grid", gap: "8px" }}>
                  <strong style={{ fontSize: "14px" }}>Similar available options</strong>
                  {alternativesQuery.data.map((alt) => (
                    <button
                      key={alt.listing_id}
                      type="button"
                      className="btn btn-sm"
                      style={{ justifyContent: "space-between" }}
                      onClick={() => setSelectedListing(alt)}
                    >
                      <span>
                        {alt.make} {alt.model_name}
                      </span>
                      <span className="mono">{formatInr(alt.asking_price)}</span>
                    </button>
                  ))}
                </div>
              ) : null}
            </>
          )}
        </aside>
      </div>

      <ConfirmDialog
        open={createOpen}
        title="Add draft vehicle listing"
        description="New vehicles always start as unpublished drafts until showroom inspection passes."
        confirmLabel="Save draft vehicle"
        isBusy={createDraftMutation.isPending}
        onCancel={resetCreateModal}
        onConfirm={validateAndCreateDraft}
      >
        <form onSubmit={handleCreateFormSubmit} style={{ display: "grid", gap: "10px" }}>
          <ErrorBanner error={createError} />
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>Stock number</span>
              <input
                className="input"
                placeholder="STK-2026-041"
                value={stockNumber}
                onChange={(e) => setStockNumber(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Branch ID</span>
              <input
                className="input"
                type="number"
                min={1}
                value={locationIdInput}
                onChange={(e) => setLocationIdInput(e.target.value)}
              />
            </label>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>Make</span>
              <input className="input" placeholder="Hyundai" value={make} onChange={(e) => setMake(e.target.value)} />
            </label>
            <label className="field">
              <span>Model</span>
              <input className="input" placeholder="Creta" value={modelName} onChange={(e) => setModelName(e.target.value)} />
            </label>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>Variant</span>
              <input className="input" placeholder="SX (O)" value={variant} onChange={(e) => setVariant(e.target.value)} />
            </label>
            <label className="field">
              <span>Body type</span>
              <select className="select" value={bodyType} onChange={(e) => setBodyType(e.target.value)}>
                <option value="suv">SUV</option>
                <option value="sedan">Sedan</option>
                <option value="hatchback">Hatchback</option>
                <option value="mpv">MPV</option>
                <option value="ev">EV</option>
              </select>
            </label>
            <label className="field">
              <span>Year</span>
              <input className="input" type="number" min={1980} max={2035} value={regYear} onChange={(e) => setRegYear(e.target.value)} />
            </label>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>Fuel</span>
              <select className="select" value={fuelType} onChange={(e) => setFuelType(e.target.value)}>
                <option value="petrol">Petrol</option>
                <option value="diesel">Diesel</option>
                <option value="electric">Electric</option>
                <option value="hybrid">Hybrid</option>
                <option value="cng">CNG</option>
              </select>
            </label>
            <label className="field">
              <span>Transmission</span>
              <select className="select" value={transmission} onChange={(e) => setTransmission(e.target.value)}>
                <option value="automatic">Automatic</option>
                <option value="manual">Manual</option>
              </select>
            </label>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
            <label className="field">
              <span>Asking price (₹)</span>
              <input className="input" type="number" min={1} value={askingPrice} onChange={(e) => setAskingPrice(e.target.value)} />
            </label>
            <label className="field">
              <span>Odometer (km)</span>
              <input className="input" type="number" min={0} value={odometerKm} onChange={(e) => setOdometerKm(e.target.value)} />
            </label>
          </div>
          <label className="field">
            <span>Public summary (optional)</span>
            <textarea className="textarea" rows={2} value={publicSummary} onChange={(e) => setPublicSummary(e.target.value)} />
          </label>
        </form>
      </ConfirmDialog>
    </section>
  );
}
