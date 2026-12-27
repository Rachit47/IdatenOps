import { beforeEach, describe, expect, it, vi } from "vitest";
import { streamAssistantEvents } from "@/lib/api/sseClient";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import type { AssistantStreamEvent } from "@/types/savitar";

describe("sseClient", () => {
  beforeEach(() => {
    useAuthSessionStore.setState({
      accessToken: "bearer-token-123",
      refreshToken: null,
      actor: {
        user_id: 7,
        tenant_id: 4,
        identity_type: "dealership_owner",
        email: "o@dealer.test",
        display_name: "Owner",
        permissions: ["ai.invoke"],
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

  it("sends Bearer auth, resumes with since_sequence, parses split frames, and stops cleanly on EOF", async () => {
    const encoder = new TextEncoder();
    const chunks = [
      encoder.encode(
        'id: 1\nevent: run_started\ndata: {"run_uuid":"run-1","sequence":1,"event_type":"run_started","summary":"Started","data":{},"timestamp_utc":"2026-12-28T00:00:00Z"}\n\n',
      ),
      encoder.encode(
        'id: 2\nevent: approval_required\ndata: {"run_uuid":"run-1","sequence":2,"event_type":"approval_required","summary":"Waiting for human"',
      ),
      encoder.encode(',"data":{},"timestamp_utc":"2026-12-28T00:00:01Z"}\n\n'),
    ];

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(chunk);
        controller.close();
      },
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      expect(String(input)).toContain("/api/v1/assistant/runs/run-1/events?since_sequence=0");
      const headers = new Headers(init?.headers);
      expect(headers.get("Authorization")).toBe("Bearer bearer-token-123");
      expect(headers.get("X-Tenant-ID")).toBe("4");
      return new Response(stream, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const received: AssistantStreamEvent[] = [];
    let completedWith = -1;
    const last = await streamAssistantEvents({
      runUuid: "run-1",
      sinceSequence: 0,
      onEvent: (event) => received.push(event),
      onComplete: (seq) => {
        completedWith = seq;
      },
    });

    expect(received.map((e) => e.event_type)).toEqual(["run_started", "approval_required"]);
    expect(last).toBe(2);
    expect(completedWith).toBe(2);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
