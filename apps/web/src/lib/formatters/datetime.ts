const IST_DATE_TIME_FORMATTER = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: true,
});

const IST_DATE_FORMATTER = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "short",
  year: "numeric",
});

function parseTimestamp(value: string | Date | null | undefined): Date | null {
  if (!value) return null;
  const parsed = value instanceof Date ? value : new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function formatDateTimeIst(value: string | Date | null | undefined): string {
  const date = parseTimestamp(value);
  if (!date) return "—";
  return `${IST_DATE_TIME_FORMATTER.format(date)} IST`;
}

export function formatDateIst(value: string | Date | null | undefined): string {
  const date = parseTimestamp(value);
  if (!date) return "—";
  return IST_DATE_FORMATTER.format(date);
}

export function formatOverdueAge(
  dueAtUtc: string | Date | null | undefined,
  nowMs = Date.now(),
): { label: string; severity: "ok" | "d1" | "d2" | "d3" } {
  const due = parseTimestamp(dueAtUtc);
  if (!due) return { label: "No due date", severity: "ok" };
  const diffMinutes = Math.floor((nowMs - due.getTime()) / 60_000);
  if (diffMinutes <= 0) return { label: "On schedule", severity: "ok" };
  const hours = Math.floor(diffMinutes / 60);
  if (hours < 24) {
    return { label: `${Math.max(1, hours)}h overdue`, severity: "d1" };
  }
  const days = Math.floor(hours / 24);
  if (days <= 2) return { label: `${days}d overdue`, severity: "d1" };
  if (days <= 7) return { label: `${days}d overdue`, severity: "d2" };
  return { label: `${days}d overdue`, severity: "d3" };
}
