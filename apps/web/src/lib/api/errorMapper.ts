import type { ApiErrorEnvelope, AppClientError, FieldValidationIssue } from "@/types/api";

const ERROR_TITLES: Record<string, string> = {
  authentication_required: "Sign-in required",
  invalid_credentials: "Could not sign in",
  account_locked: "Account temporarily locked",
  machine_login_forbidden: "Interactive sign-in blocked",
  ambiguous_tenant_email: "Dealership ID required",
  session_revoked: "Session expired",
  permission_denied: "Action restricted",
  tenant_access_denied: "Dealership access denied",
  human_actor_required: "Human approval required",
  conflict: "Record changed — refresh needed",
  vehicle_checked_out: "Vehicle currently out on test drive",
  booking_state_conflict: "Booking already updated",
  policy_state_conflict: "Policy status already updated",
  lead_stage_conflict: "Lead stage already updated",
  task_state_conflict: "Task status already updated",
  listing_state_conflict: "Listing status already updated",
  validation_error: "Please check the highlighted fields",
  rate_limit_exceeded: "Too many requests",
  service_unavailable: "Service temporarily unavailable",
  not_found: "Record not found",
};

function parseFieldErrors(details: unknown): FieldValidationIssue[] {
  if (!Array.isArray(details)) return [];
  const issues: FieldValidationIssue[] = [];
  for (const entry of details) {
    if (!entry || typeof entry !== "object") continue;
    const record = entry as Record<string, unknown>;
    const rawLoc = Array.isArray(record.loc) ? record.loc : [];
    const fieldName = rawLoc
      .filter((segment) => segment !== "body" && segment !== "query" && segment !== "path")
      .map((segment) => String(segment))
      .join(".");
    const message = typeof record.msg === "string" ? record.msg : "Invalid value.";
    if (fieldName) {
      issues.push({ field: fieldName, message });
    }
  }
  return issues;
}

export function mapHttpError(
  status: number,
  body: unknown,
  headers?: Headers | null,
): AppClientError {
  const envelope =
    body && typeof body === "object" ? (body as Partial<ApiErrorEnvelope>) : null;
  const apiError = envelope?.error;
  const code = apiError?.code ?? `http_${status}`;
  const requestId =
    apiError?.request_id ?? headers?.get("x-request-id") ?? null;
  const retryHeader = headers?.get("retry-after");
  const retryAfterSeconds =
    retryHeader && /^\d+$/.test(retryHeader) ? Number(retryHeader) : null;

  let message =
    typeof apiError?.message === "string" && apiError.message.trim()
      ? apiError.message
      : "The request could not be completed. Please try again.";

  if (status === 401 && !apiError?.message) {
    message = "Your session has expired. Please sign in again.";
  } else if (status === 403 && !apiError?.message) {
    message = "Your account does not have permission to perform this action.";
  } else if (status === 429) {
    message = retryAfterSeconds
      ? `Too many requests. Please wait ${retryAfterSeconds} seconds before trying again.`
      : "Too many requests. Please slow down and try again shortly.";
  } else if (status >= 500 && !apiError?.message) {
    message = "Something went wrong on the server. Share the reference ID below if it persists.";
  }

  const title =
    ERROR_TITLES[code] ??
    (status === 409
      ? "Conflict detected"
      : status === 403
        ? "Access denied"
        : status === 404
          ? "Not found"
          : status >= 500
            ? "Server error"
            : "Request failed");

  return {
    status,
    code,
    title,
    message,
    requestId,
    retryAfterSeconds,
    fieldErrors: parseFieldErrors(apiError?.details),
    isNetworkError: false,
  };
}

export function mapNetworkError(cause: unknown): AppClientError {
  const isAbort = cause instanceof DOMException && cause.name === "AbortError";
  return {
    status: 0,
    code: isAbort ? "request_cancelled" : "network_offline",
    title: isAbort ? "Request cancelled" : "Unable to reach IdatenOps",
    message: isAbort
      ? "The request was cancelled."
      : "Check that the API server is running and try again.",
    requestId: null,
    retryAfterSeconds: null,
    fieldErrors: [],
    isNetworkError: true,
  };
}

export function isAppClientError(value: unknown): value is AppClientError {
  return (
    value !== null &&
    typeof value === "object" &&
    "status" in value &&
    "code" in value &&
    "message" in value &&
    "isNetworkError" in value
  );
}

export function makeClientError(
  partial: Pick<AppClientError, "status" | "code" | "title" | "message"> &
    Partial<Omit<AppClientError, "status" | "code" | "title" | "message">>,
): AppClientError {
  return {
    requestId: null,
    retryAfterSeconds: null,
    fieldErrors: [],
    isNetworkError: false,
    ...partial,
  };
}

export function asClientError(error: unknown): AppClientError {
  if (isAppClientError(error)) return error;
  return mapNetworkError(error);
}
