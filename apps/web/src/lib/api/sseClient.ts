import { useAuthSessionStore } from "@/stores/authSessionStore";
import { mapHttpError, mapNetworkError } from "@/lib/api/errorMapper";
import type { AssistantStreamEvent, AssistantStreamEventType } from "@/types/savitar";

export interface StreamAssistantEventsOptions {
  runUuid: string;
  sinceSequence?: number;
  signal?: AbortSignal;
  onEvent: (event: AssistantStreamEvent) => void;
  onComplete?: (lastSequence: number) => void;
}

const KNOWN_STREAM_EVENTS = new Set<string>([
  "run_started",
  "intent_identified",
  "plan_created",
  "step_started",
  "tool_started",
  "tool_completed",
  "evidence_found",
  "decision_ready",
  "navigation_requested",
  "proposal_created",
  "approval_required",
  "action_executed",
  "run_completed",
  "run_failed",
]);

function parseSseFrame(rawFrame: string): AssistantStreamEvent | null {
  const lines = rawFrame.split(/\r?\n/);
  let eventName = "";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (dataLines.length === 0) return null;

  try {
    const parsed = JSON.parse(dataLines.join("\n")) as Partial<AssistantStreamEvent>;
    const resolvedType = (parsed.event_type ?? eventName) as string;
    if (!KNOWN_STREAM_EVENTS.has(resolvedType)) return null;
    if (typeof parsed.sequence !== "number" || typeof parsed.summary !== "string") {
      return null;
    }
    return {
      run_uuid: String(parsed.run_uuid ?? ""),
      sequence: parsed.sequence,
      event_type: resolvedType as AssistantStreamEventType,
      summary: parsed.summary,
      data: parsed.data && typeof parsed.data === "object" ? parsed.data : {},
      timestamp_utc: String(parsed.timestamp_utc ?? new Date().toISOString()),
    };
  } catch {
    return null;
  }
}

/**
 * Fetch-based ReadableStream SSE client.
 * Native window.EventSource cannot attach Authorization: Bearer headers.
 * Treats clean EOF as stream-complete (backend currently emits buffered frames cleanly).
 */
export async function streamAssistantEvents({
  runUuid,
  sinceSequence = 0,
  signal,
  onEvent,
  onComplete,
}: StreamAssistantEventsOptions): Promise<number> {
  const { accessToken, actor, activeTenantOverrideId } = useAuthSessionStore.getState();
  const headers = new Headers({
    Accept: "text/event-stream",
    "X-Request-ID":
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `sse-${Date.now()}`,
  });
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  if (actor) {
    const tenantId =
      actor.identity_type === "platform_admin" && activeTenantOverrideId !== null
        ? activeTenantOverrideId
        : actor.tenant_id;
    if (tenantId !== null) {
      headers.set("X-Tenant-ID", String(tenantId));
    }
  }

  const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
  const encodedRun = encodeURIComponent(runUuid);
  const url = `${baseUrl}/api/v1/assistant/runs/${encodedRun}/events?since_sequence=${sinceSequence}`;

  let response: Response;
  try {
    response = await fetch(url, { method: "GET", headers, signal });
  } catch (error) {
    throw mapNetworkError(error);
  }

  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    throw mapHttpError(response.status, body, response.headers);
  }

  let lastSequence = sinceSequence;
  const reader = response.body?.getReader();
  if (!reader) {
    onComplete?.(lastSequence);
    return lastSequence;
  }

  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        const event = parseSseFrame(frame);
        if (event && event.sequence > lastSequence) {
          lastSequence = event.sequence;
          onEvent(event);
        }
      }
    }
    // Flush trailing frame without double newline if present.
    if (buffer.trim()) {
      const trailing = parseSseFrame(buffer);
      if (trailing && trailing.sequence > lastSequence) {
        lastSequence = trailing.sequence;
        onEvent(trailing);
      }
    }
  } finally {
    reader.releaseLock();
  }

  onComplete?.(lastSequence);
  return lastSequence;
}
