import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "@/lib/api/httpClient";
import { mapHttpError } from "@/lib/api/errorMapper";
import { useAuthSessionStore } from "@/stores/authSessionStore";

describe("errorMapper", () => {
  it("extracts request_id, retry-after, and validation field errors", () => {
    const mapped422 = mapHttpError(
      422,
      {
        error: {
          code: "validation_error",
          message: "Request validation failed.",
          request_id: "req-1234",
          details: [{ loc: ["body", "email"], msg: "Invalid email" }],
        },
      },
      new Headers(),
    );
    expect(mapped422.requestId).toBe("req-1234");
    expect(mapped422.fieldErrors).toEqual([{ field: "email", message: "Invalid email" }]);

    const mapped429 = mapHttpError(
      429,
      { error: { code: "rate_limit_exceeded", message: "Slow down", request_id: "req-429" } },
      new Headers({ "Retry-After": "15" }),
    );
    expect(mapped429.retryAfterSeconds).toBe(15);
    expect(mapped429.message).toContain("15 seconds");
  });
});

describe("httpClient single-flight 401 refresh", () => {
  beforeEach(() => {
    useAuthSessionStore.setState({
      accessToken: "expired-access",
      refreshToken: "valid-refresh",
      actor: {
        user_id: 1,
        tenant_id: 10,
        identity_type: "dealership_owner",
        email: "owner@dealer.test",
        display_name: "Owner",
        permissions: ["leads.read"],
        team_ids: [],
        location_ids: [],
        linked_prospect_id: null,
        linked_team_member_id: null,
        acting_agent_code: null,
        requesting_user_id: null,
      },
      activeTenantOverrideId: null,
      isBootstrapped: true,
    });
  });

  it("issues exactly one refresh request when multiple parallel calls get 401", async () => {
    let refreshCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/refresh")) {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 15));
        return new Response(
          JSON.stringify({
            access_token: "fresh-access",
            refresh_token: "fresh-refresh",
            token_type: "bearer",
            expires_in_seconds: 1800,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      const headers = new Headers(init?.headers);
      expect(headers.get("X-Tenant-ID")).toBe("10");
      expect(headers.get("X-Request-ID")).toBeTruthy();

      if (headers.get("Authorization") === "Bearer expired-access") {
        return new Response(
          JSON.stringify({
            error: { code: "token_expired", message: "Expired", request_id: "r1" },
          }),
          { status: 401, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    vi.stubGlobal("fetch", fetchMock);

    const results = await Promise.all([
      apiRequest<{ ok: boolean }>("/api/v1/leads"),
      apiRequest<{ ok: boolean }>("/api/v1/locations"),
      apiRequest<{ ok: boolean }>("/api/v1/teams"),
      apiRequest<{ ok: boolean }>("/api/v1/tasks"),
    ]);

    expect(refreshCalls).toBe(1);
    expect(results).toEqual([{ ok: true }, { ok: true }, { ok: true }, { ok: true }]);
    expect(useAuthSessionStore.getState().accessToken).toBe("fresh-access");
    expect(useAuthSessionStore.getState().refreshToken).toBe("fresh-refresh");
  });
});
