import { useAuthSessionStore } from "@/stores/authSessionStore";
import { mapHttpError, mapNetworkError } from "@/lib/api/errorMapper";
import type { TokenPair } from "@/types/auth";

export interface HttpRequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | null | undefined>;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  skipAuth?: boolean;
  skipRefresh?: boolean;
  correlationId?: string;
}

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const SESSION_CORRELATION_ID = createSafeCorrelationId();

// Single-flight refresh lock so parallel 401 responses trigger exactly one refresh call.
let activeRefreshPromise: Promise<string | null> | null = null;

function createSafeCorrelationId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function buildUrl(
  path: string,
  query?: HttpRequestOptions["query"],
): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const fullPath = `${API_BASE_URL}${normalizedPath}`;
  if (!query) return fullPath;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  const queryString = params.toString();
  return queryString ? `${fullPath}?${queryString}` : fullPath;
}

function logDevTelemetry(entry: {
  method: string;
  path: string;
  status: number;
  durationMs: number;
  requestId: string;
}): void {
  if (!import.meta.env.DEV) return;
  // Never log tokens, request bodies, or customer PII.
  console.debug(
    `[IdatenOps API] ${entry.method} ${entry.path} -> ${entry.status} (${entry.durationMs}ms) req=${entry.requestId}`,
  );
}

async function performSingleFlightRefresh(): Promise<string | null> {
  if (activeRefreshPromise) {
    return activeRefreshPromise;
  }
  const refreshToken = useAuthSessionStore.getState().refreshToken;
  if (!refreshToken) {
    useAuthSessionStore.getState().clearSession();
    return null;
  }

  activeRefreshPromise = (async () => {
    try {
      const response = await fetch(buildUrl("/api/v1/auth/refresh"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Request-ID": createSafeCorrelationId(),
          "X-Correlation-ID": SESSION_CORRELATION_ID,
        },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) {
        useAuthSessionStore.getState().clearSession();
        return null;
      }
      const nextTokens = (await response.json()) as TokenPair;
      useAuthSessionStore.getState().setTokens(nextTokens);
      return nextTokens.access_token;
    } catch {
      return null;
    } finally {
      activeRefreshPromise = null;
    }
  })();

  return activeRefreshPromise;
}

export async function refreshAccessTokenSingleFlight(): Promise<string | null> {
  return performSingleFlightRefresh();
}

export async function apiRequest<TResponse>(
  path: string,
  options: HttpRequestOptions = {},
): Promise<TResponse> {
  const method = options.method ?? "GET";
  const url = buildUrl(path, options.query);
  const requestId = createSafeCorrelationId();
  const correlationId = options.correlationId ?? SESSION_CORRELATION_ID;
  const startedAt = performance.now();

  const buildHeaders = (accessToken: string | null): Headers => {
    const headers = new Headers(options.headers);
    headers.set("X-Request-ID", requestId);
    headers.set("X-Correlation-ID", correlationId);
    if (options.body !== undefined && !(options.body instanceof FormData)) {
      headers.set("Content-Type", "application/json");
    }
    if (!options.skipAuth && accessToken) {
      headers.set("Authorization", `Bearer ${accessToken}`);
    }
    const { actor, activeTenantOverrideId } = useAuthSessionStore.getState();
    if (!options.skipAuth && actor) {
      const effectiveTenantId =
        actor.identity_type === "platform_admin" && activeTenantOverrideId !== null
          ? activeTenantOverrideId
          : actor.tenant_id;
      if (effectiveTenantId !== null) {
        headers.set("X-Tenant-ID", String(effectiveTenantId));
      }
    }
    return headers;
  };

  const execute = async (accessToken: string | null): Promise<Response> => {
    try {
      return await fetch(url, {
        method,
        headers: buildHeaders(accessToken),
        body:
          options.body === undefined
            ? undefined
            : options.body instanceof FormData
              ? options.body
              : JSON.stringify(options.body),
        signal: options.signal,
      });
    } catch (error) {
      throw mapNetworkError(error);
    }
  };

  let response = await execute(useAuthSessionStore.getState().accessToken);

  if (
    response.status === 401 &&
    !options.skipAuth &&
    !options.skipRefresh &&
    useAuthSessionStore.getState().refreshToken
  ) {
    const freshAccessToken = await performSingleFlightRefresh();
    if (freshAccessToken) {
      response = await execute(freshAccessToken);
    }
  }

  logDevTelemetry({
    method,
    path,
    status: response.status,
    durationMs: Math.round(performance.now() - startedAt),
    requestId: response.headers.get("x-request-id") ?? requestId,
  });

  if (!response.ok) {
    let errorBody: unknown = null;
    try {
      errorBody = await response.json();
    } catch {
      errorBody = null;
    }
    throw mapHttpError(response.status, errorBody, response.headers);
  }

  if (response.status === 204) {
    return undefined as TResponse;
  }
  return (await response.json()) as TResponse;
}
