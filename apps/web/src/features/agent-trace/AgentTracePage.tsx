import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { Icon } from "@/components/icons/Icon";
import { SavitarReactorCore } from "@/components/savitar/SavitarReactorCore";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { KeyValueList } from "@/components/ui/ReadableDataView";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { streamAssistantEvents } from "@/lib/api/sseClient";
import { formatDateTimeIst } from "@/lib/formatters/datetime";
import { formatLabel, STREAM_EVENT_LABELS } from "@/lib/formatters/labels";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import type { AssistantStreamEvent, SavitarCoreState } from "@/types/savitar";

type StreamLifecycle = "idle" | "streaming" | "completed" | "error";

function coreStateForEvents(
  events: AssistantStreamEvent[],
  lifecycle: StreamLifecycle,
): SavitarCoreState {
  if (lifecycle === "error") return "blocked";
  const last = events[events.length - 1];
  if (!last) return lifecycle === "streaming" ? "thinking" : "idle";
  if (last.event_type === "run_failed") return "blocked";
  if (last.event_type === "approval_required") return "confirmation";
  if (last.event_type === "action_executed") return "acting";
  if (last.event_type === "run_completed") return "idle";
  return "thinking";
}

function eventBadgeTone(eventType: AssistantStreamEvent["event_type"]): BadgeTone {
  if (eventType === "run_failed") return "danger";
  if (eventType === "approval_required" || eventType === "proposal_created") return "warning";
  if (eventType === "action_executed" || eventType === "run_completed") return "success";
  return "agent";
}

export function AgentTracePage(): ReactNode {
  const { runUuid = "" } = useParams();
  const reducedMotion = useWorkspaceUiStore((s) => s.reducedMotion);

  const [events, setEvents] = useState<AssistantStreamEvent[]>([]);
  const [lifecycle, setLifecycle] = useState<StreamLifecycle>("idle");
  const [lastSequence, setLastSequence] = useState(0);
  const [streamError, setStreamError] = useState<AppClientError | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const startStream = useCallback(
    async (resumeFromSequence: number) => {
      if (!runUuid) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setLifecycle("streaming");
      setStreamError(null);
      try {
        const finalSeq = await streamAssistantEvents({
          runUuid,
          sinceSequence: resumeFromSequence,
          signal: controller.signal,
          onEvent: (event) => {
            setEvents((prev) =>
              prev.some((item) => item.sequence === event.sequence) ? prev : [...prev, event],
            );
            setLastSequence((prev) => Math.max(prev, event.sequence));
          },
          onComplete: (seq) => {
            setLastSequence((prev) => Math.max(prev, seq));
            setLifecycle("completed");
          },
        });
        setLastSequence((prev) => Math.max(prev, finalSeq));
      } catch (err) {
        if (controller.signal.aborted) return;
        setStreamError(err as AppClientError);
        setLifecycle("error");
      }
    },
    [runUuid],
  );

  useEffect(() => {
    setEvents([]);
    setLastSequence(0);
    void startStream(0);
    return () => {
      abortRef.current?.abort();
    };
  }, [runUuid, startStream]);

  const coreState = coreStateForEvents(events, lifecycle);

  return (
    <section aria-labelledby="trace-heading">
      <div className="page-header">
        <div>
          <Link to="/workspace/activity" style={{ fontSize: "13px", color: "var(--color-text-secondary)", textDecoration: "none" }}>
            ← Activity Ledger
          </Link>
          <h1 id="trace-heading" style={{ marginTop: "6px" }}>
            Agent Run Trace
          </h1>
          <p className="mono" style={{ fontSize: "13px" }}>
            {runUuid}
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn"
            onClick={() => void startStream(lastSequence)}
            disabled={lifecycle === "streaming"}
          >
            <Icon name="refresh" size={16} />
            {lifecycle === "completed" ? "Check for new events" : "Resume stream"}
          </button>
        </div>
      </div>

      <div
        className="surface-card"
        style={{
          padding: "20px",
          display: "flex",
          gap: "20px",
          alignItems: "center",
          flexWrap: "wrap",
          marginBottom: "16px",
        }}
      >
        <SavitarReactorCore
          state={coreState}
          size={88}
          reducedMotion={reducedMotion}
          label="Agent Savitar trace state"
        />
        <div style={{ display: "grid", gap: "6px" }}>
          <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
            <strong style={{ font: "700 18px/1.2 var(--font-family-display)" }}>
              {lifecycle === "streaming"
                ? "Streaming events…"
                : lifecycle === "completed"
                  ? "Stream completed cleanly"
                  : lifecycle === "error"
                    ? "Stream interrupted"
                    : "Ready"}
            </strong>
            <StatusBadge
              label={`${events.length} events · seq #${lastSequence}`}
              tone={lifecycle === "error" ? "danger" : lifecycle === "completed" ? "success" : "agent"}
            />
          </div>
          <span style={{ fontSize: "13px", color: "var(--color-text-secondary)" }}>
            Authenticated via fetch ReadableStream SSE (supports resume from sequence #{lastSequence}).
          </span>
        </div>
      </div>

      <ErrorBanner error={streamError} onRetry={() => void startStream(lastSequence)} />

      <div className="trace-timeline" style={{ marginTop: streamError ? "16px" : 0 }}>
        {events.length === 0 ? (
          <div className="surface-card" style={{ padding: "24px", textAlign: "center" }}>
            <p style={{ margin: 0, color: "var(--color-text-secondary)", fontSize: "14px" }}>
              {lifecycle === "streaming"
                ? "Waiting for trace events from Agent Savitar…"
                : "No events recorded for this run yet."}
            </p>
          </div>
        ) : (
          events.map((event) => {
            const stepStatus =
              event.event_type === "run_failed"
                ? "failed"
                : event.event_type === "approval_required"
                  ? "confirmation"
                  : "active";
            const hasData = Object.keys(event.data).length > 0;
            return (
              <article key={event.sequence} className="trace-step" data-status={stepStatus}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "10px", flexWrap: "wrap" }}>
                  <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
                    <span className="mono" style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                      #{event.sequence}
                    </span>
                    <StatusBadge
                      label={formatLabel(STREAM_EVENT_LABELS, event.event_type)}
                      tone={eventBadgeTone(event.event_type)}
                    />
                  </div>
                  <span style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                    {formatDateTimeIst(event.timestamp_utc)}
                  </span>
                </div>
                <p style={{ margin: "4px 0 0", fontSize: "14px" }}>{event.summary}</p>
                {hasData ? (
                  <details style={{ marginTop: "6px" }}>
                    <summary style={{ fontSize: "12px", cursor: "pointer", color: "var(--color-text-secondary)" }}>
                      View step details
                    </summary>
                    <div style={{ marginTop: "6px" }}>
                      <KeyValueList data={event.data} emptyLabel="No extra details for this step." />
                    </div>
                  </details>
                ) : null}
              </article>
            );
          })
        )}
      </div>
    </section>
  );
}
