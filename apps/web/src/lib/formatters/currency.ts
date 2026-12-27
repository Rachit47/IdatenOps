const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

export function formatInr(amount: number | string | null | undefined): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  const numeric = typeof amount === "number" ? amount : Number(amount);
  if (!Number.isFinite(numeric)) return "—";
  return inrFormatter.format(numeric);
}

export function formatInrCompact(amount: number | string | null | undefined): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  const numeric = typeof amount === "number" ? amount : Number(amount);
  if (!Number.isFinite(numeric)) return "—";
  const abs = Math.abs(numeric);
  if (abs >= 10_000_000) {
    return `₹${(numeric / 10_000_000).toFixed(2).replace(/\.00$/, "")} Cr`;
  }
  if (abs >= 100_000) {
    return `₹${(numeric / 100_000).toFixed(2).replace(/\.00$/, "")} L`;
  }
  return inrFormatter.format(numeric);
}

export function formatKilometres(km: number | null | undefined): string {
  if (km === null || km === undefined || !Number.isFinite(km)) return "—";
  return `${new Intl.NumberFormat("en-IN").format(Math.round(km))} km`;
}
