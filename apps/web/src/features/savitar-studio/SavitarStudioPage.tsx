import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Icon } from "@/components/icons/Icon";
import { SavitarReactorCore } from "@/components/savitar/SavitarReactorCore";
import { dispatchSavitarCommand } from "@/components/savitar/SavitarCommandDispatcher";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { assistantApi, type VoiceLanguage } from "@/lib/api/endpoints/assistantApi";
import { ownerAndGovernanceApi } from "@/lib/api/endpoints/ownerAndGovernanceApi";
import { asClientError, makeClientError } from "@/lib/api/errorMapper";
import { formatDateTimeIst } from "@/lib/formatters/datetime";
import { startMicAmplitudeReader, type MicAmplitudeHandle } from "@/lib/voice/audioAnalyser";
import {
  cancelSpeech,
  isSpeechRecognitionSupported,
  speakText,
  startSpeechRecognition,
  type RecognitionSession,
} from "@/lib/voice/speechAdapter";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useSavitarStore } from "@/stores/savitarStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { AppClientError } from "@/types/api";
import type { MemoryScope } from "@/types/governance";

export function SavitarStudioPage(): ReactNode {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const hasPermission = useAuthSessionStore((s) => s.hasPermission);
  const reducedMotion = useWorkspaceUiStore((s) => s.reducedMotion);
  const pushToast = useWorkspaceUiStore((s) => s.pushToast);

  const coreState = useSavitarStore((s) => s.coreState);
  const language = useSavitarStore((s) => s.language);
  const ttsEnabled = useSavitarStore((s) => s.ttsEnabled);
  const transcriptDraft = useSavitarStore((s) => s.transcriptDraft);
  const lastResponseText = useSavitarStore((s) => s.lastResponseText);
  const setCoreState = useSavitarStore((s) => s.setCoreState);
  const setLanguage = useSavitarStore((s) => s.setLanguage);
  const setTtsEnabled = useSavitarStore((s) => s.setTtsEnabled);
  const setTranscriptDraft = useSavitarStore((s) => s.setTranscriptDraft);
  const setResponse = useSavitarStore((s) => s.setResponse);
  const setBlocked = useSavitarStore((s) => s.setBlocked);
  const setPendingConfirmation = useSavitarStore((s) => s.setPendingConfirmation);
  const setHighlight = useSavitarStore((s) => s.setHighlight);
  const resetInteraction = useSavitarStore((s) => s.resetInteraction);

  const canInvoke = hasPermission("ai.invoke");
  const canReadMemory = hasPermission("ai.memory.read");
  const canWriteMemory = hasPermission("ai.memory.write");

  const [micLevel, setMicLevel] = useState(0);
  const [studioError, setStudioError] = useState<AppClientError | null>(null);
  const recognitionRef = useRef<RecognitionSession | null>(null);
  const micHandleRef = useRef<MicAmplitudeHandle | null>(null);
  const rafRef = useRef(0);

  // Two-level memory inspector state
  const [scope, setScope] = useState<MemoryScope>("session");
  const [memoryKey, setMemoryKey] = useState("");
  const [memoryValueJson, setMemoryValueJson] = useState('{"preference": "compact"}');
  const [memoryError, setMemoryError] = useState<AppClientError | null>(null);
  const [deleteTargetKey, setDeleteTargetKey] = useState<string | null>(null);

  const memoryQuery = useQuery({
    queryKey: ["savitar", "memory", scope],
    queryFn: () => ownerAndGovernanceApi.listMemory(scope),
    enabled: canReadMemory,
  });

  const stopListening = (): void => {
    window.cancelAnimationFrame(rafRef.current);
    recognitionRef.current?.stop();
    recognitionRef.current = null;
    micHandleRef.current?.stop();
    micHandleRef.current = null;
    setMicLevel(0);
  };

  useEffect(() => {
    return () => {
      stopListening();
      cancelSpeech();
    };
  }, []);

  const runVoiceCommand = async (text: string): Promise<void> => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setStudioError(null);
    setCoreState("thinking");
    try {
      const response = await assistantApi.sendVoiceCommand({
        transcript: trimmed,
        corrected_transcript: trimmed,
        language,
        session_verified_by_token: true,
      });

      if (response.blocked_reason) {
        setBlocked(response.blocked_reason);
        return;
      }

      if (response.structured_command) {
        const outcome = dispatchSavitarCommand(response.structured_command, {
          navigate: (to) => navigate(to),
          refreshActiveView: () => void queryClient.invalidateQueries(),
          requireHumanConfirmation: (command, summary) =>
            setPendingConfirmation({ command, summary }),
          highlightField: (fieldName, entityId) => setHighlight(fieldName, entityId),
          cancelInteraction: () => {
            cancelSpeech();
            resetInteraction();
          },
          currentPath: "/workspace/savitar",
        });
        if (outcome.status === "blocked") {
          setBlocked(outcome.reason);
          return;
        }
        if (outcome.status === "confirmation_required") {
          setResponse(response.spoken_response_text || outcome.summary, "confirmation");
          return;
        }
      }

      setResponse(response.spoken_response_text, "acting");
      if (ttsEnabled) {
        setCoreState("speaking");
        speakText({
          text: response.spoken_response_text,
          language,
          onEnd: () => setCoreState("idle"),
        });
      } else {
        setCoreState("idle");
      }
    } catch (err) {
      const mapped = asClientError(err);
      setStudioError(mapped);
      setBlocked(mapped.message);
    }
  };

  const handleToggleMic = async (): Promise<void> => {
    if (coreState === "listening") {
      stopListening();
      setCoreState("transcribing");
      return;
    }
    if (!isSpeechRecognitionSupported()) {
      setStudioError(
        makeClientError({
          status: 0,
          code: "stt_unsupported",
          title: "Voice input not supported",
          message: "Your browser does not support Web Speech recognition. Type your command below instead.",
        }),
      );
      return;
    }
    cancelSpeech();
    setStudioError(null);
    setCoreState("listening");
    const micHandle = await startMicAmplitudeReader();
    micHandleRef.current = micHandle;
    if (micHandle) {
      const pump = (): void => {
        setMicLevel(micHandle.readLevel());
        rafRef.current = window.requestAnimationFrame(pump);
      };
      rafRef.current = window.requestAnimationFrame(pump);
    }
    recognitionRef.current = startSpeechRecognition({
      language,
      onTranscript: (text) => setTranscriptDraft(text),
      onError: (msg) => {
        stopListening();
        setBlocked(msg);
      },
      onEnd: () => {
        stopListening();
        setCoreState("idle");
      },
    });
  };

  const upsertMemoryMutation = useMutation({
    mutationFn: () => {
      if (!memoryKey.trim()) {
        throw makeClientError({
          status: 422,
          code: "validation_error",
          title: "Memory key required",
          message: "Enter a descriptive key such as preferred_branch or summary_style.",
        });
      }
      let parsedValue: Record<string, unknown>;
      try {
        const raw = JSON.parse(memoryValueJson) as unknown;
        if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
          throw new Error("Expected JSON object");
        }
        parsedValue = raw as Record<string, unknown>;
      } catch {
        throw makeClientError({
          status: 422,
          code: "invalid_json",
          title: "Invalid JSON object",
          message: "Memory value must be a valid JSON object.",
        });
      }
      return ownerAndGovernanceApi.upsertMemory(scope, memoryKey, parsedValue);
    },
    onSuccess: (entry) => {
      setMemoryError(null);
      setMemoryKey("");
      void queryClient.invalidateQueries({ queryKey: ["savitar", "memory", scope] });
      pushToast({
        title: `Saved "${entry.memory_key}" to ${scope} memory`,
        tone: "success",
      });
    },
    onError: (err) => setMemoryError(asClientError(err)),
  });

  const deleteMemoryMutation = useMutation({
    mutationFn: (key: string) => ownerAndGovernanceApi.deleteMemory(scope, key),
    onSuccess: () => {
      setDeleteTargetKey(null);
      setMemoryError(null);
      void queryClient.invalidateQueries({ queryKey: ["savitar", "memory", scope] });
      pushToast({ title: "Memory entry removed", tone: "info" });
    },
    onError: (err) => {
      setDeleteTargetKey(null);
      setMemoryError(asClientError(err));
    },
  });

  const handleCommandSubmit = (event: FormEvent): void => {
    event.preventDefault();
    void runVoiceCommand(transcriptDraft);
  };

  return (
    <section aria-labelledby="savitar-studio-heading">
      <div className="page-header">
        <div>
          <h1 id="savitar-studio-heading">Agent Savitar Studio</h1>
          <p>
            Full voice & command console plus transparent inspection of Savitar’s two-level tenant-scoped memory.
          </p>
        </div>
        <div className="page-actions">
          <select
            className="select"
            style={{ width: "auto" }}
            aria-label="Voice language"
            value={language}
            onChange={(e) => setLanguage(e.target.value as VoiceLanguage)}
          >
            <option value="en-IN">English (India)</option>
            <option value="hi-IN">Hindi (India)</option>
            <option value="hinglish">Hinglish</option>
          </select>
          <button
            type="button"
            className="btn"
            onClick={() => {
              if (ttsEnabled) cancelSpeech();
              setTtsEnabled(!ttsEnabled);
            }}
          >
            <Icon name="speak" size={16} />
            Voice reply: {ttsEnabled ? "On" : "Off"}
          </button>
        </div>
      </div>

      <ErrorBanner error={studioError} />

      <div className="review-split" style={{ marginTop: studioError ? "16px" : 0 }}>
        <div className="surface-card" style={{ padding: "24px", display: "grid", gap: "18px" }}>
          <div style={{ display: "grid", justifyItems: "center", gap: "12px" }}>
            <SavitarReactorCore
              state={coreState}
              size={220}
              micLevel={micLevel}
              reducedMotion={reducedMotion}
              label={`Agent Savitar core status: ${coreState}`}
            />
            <StatusBadge
              label={coreState.charAt(0).toUpperCase() + coreState.slice(1)}
              tone={
                coreState === "blocked"
                  ? "danger"
                  : coreState === "confirmation"
                    ? "warning"
                    : coreState === "acting"
                      ? "success"
                      : "agent"
              }
            />
          </div>

          <p style={{ margin: 0, textAlign: "center", fontSize: "14px", color: "var(--color-text-secondary)" }}>
            {lastResponseText}
          </p>

          {canInvoke ? (
            <form onSubmit={handleCommandSubmit} style={{ display: "grid", gap: "10px" }}>
              <label className="field">
                <span>Editable transcript or command</span>
                <textarea
                  className="textarea"
                  rows={2}
                  placeholder="Try: Show overdue SUV leads or Open Owner Command Centre…"
                  value={transcriptDraft}
                  onChange={(e) => setTranscriptDraft(e.target.value)}
                />
              </label>
              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                <button
                  type="button"
                  className={coreState === "listening" ? "btn btn-danger" : "btn btn-agent"}
                  onClick={() => void handleToggleMic()}
                >
                  <Icon name="voice" size={16} />
                  {coreState === "listening" ? "Stop mic" : "Start voice"}
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={!transcriptDraft.trim() || coreState === "thinking"}
                >
                  Send to Savitar
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    stopListening();
                    cancelSpeech();
                    resetInteraction();
                  }}
                >
                  Stop / Reset
                </button>
              </div>
            </form>
          ) : (
            <EmptyState
              icon="lock"
              title="Voice assistant restricted"
              description="Your account does not have permission to invoke Agent Savitar."
            />
          )}
        </div>

        <aside className="sticky-drawer" aria-label="Two-level Savitar memory inspector">
          <div className="surface-card" style={{ padding: "18px", display: "grid", gap: "12px" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 style={{ margin: 0, font: "600 16px/1.3 var(--font-family-display)" }}>
                Memory Inspector
              </h2>
              <StatusBadge label="No PII allowed" tone="agent" icon="memory" />
            </div>
            <div style={{ display: "flex", gap: "6px" }}>
              <button
                type="button"
                className={scope === "session" ? "btn btn-sm btn-primary" : "btn btn-sm"}
                style={{ flex: 1 }}
                onClick={() => setScope("session")}
              >
                Session Context
              </button>
              <button
                type="button"
                className={scope === "business" ? "btn btn-sm btn-primary" : "btn btn-sm"}
                style={{ flex: 1 }}
                onClick={() => setScope("business")}
              >
                Business Context
              </button>
            </div>
            <p style={{ margin: 0, fontSize: "12px", color: "var(--color-text-secondary)" }}>
              Passwords, tokens, phone numbers, emails, and hidden reasoning are rejected automatically by the server.
            </p>
            <ErrorBanner error={memoryError} />

            {!canReadMemory ? (
              <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
                Memory read permission is required to inspect saved entries.
              </p>
            ) : memoryQuery.isError ? (
              <ErrorBanner error={asClientError(memoryQuery.error)} />
            ) : !memoryQuery.data || memoryQuery.data.length === 0 ? (
              <p style={{ margin: 0, fontSize: "13px", color: "var(--color-text-secondary)" }}>
                No entries stored in {scope} memory yet.
              </p>
            ) : (
              <div style={{ display: "grid", gap: "8px", maxHeight: "260px", overflowY: "auto" }}>
                {memoryQuery.data.map((entry) => (
                  <div
                    key={entry.memory_id}
                    style={{
                      border: "1px solid var(--color-border-subtle)",
                      borderRadius: "var(--radius-md)",
                      padding: "10px",
                      display: "grid",
                      gap: "6px",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
                      <strong className="mono" style={{ fontSize: "13px" }}>
                        {entry.memory_key}
                      </strong>
                      {canWriteMemory ? (
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          style={{ minHeight: "28px", padding: "0 8px" }}
                          onClick={() => setDeleteTargetKey(entry.memory_key)}
                        >
                          <Icon name="trash" size={13} />
                        </button>
                      ) : null}
                    </div>
                    <pre className="json-diff-box" style={{ maxHeight: "100px" }}>
                      {JSON.stringify(entry.memory_value, null, 2)}
                    </pre>
                    <span style={{ fontSize: "11px", color: "var(--color-text-secondary)" }}>
                      Updated {formatDateTimeIst(entry.updated_at_utc)}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {canWriteMemory ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  upsertMemoryMutation.mutate();
                }}
                style={{ display: "grid", gap: "8px", borderTop: "1px solid var(--color-border-subtle)", paddingTop: "12px" }}
              >
                <input
                  className="input mono"
                  placeholder="memory_key (e.g. summary_style)"
                  value={memoryKey}
                  onChange={(e) => setMemoryKey(e.target.value)}
                />
                <textarea
                  className="textarea mono"
                  rows={2}
                  value={memoryValueJson}
                  onChange={(e) => setMemoryValueJson(e.target.value)}
                />
                <button
                  type="submit"
                  className="btn btn-sm btn-primary"
                  disabled={upsertMemoryMutation.isPending}
                >
                  Save to {scope} memory
                </button>
              </form>
            ) : null}
          </div>
        </aside>
      </div>

      <ConfirmDialog
        open={deleteTargetKey !== null}
        title={`Remove "${deleteTargetKey}" from ${scope} memory?`}
        description="Soft-deletes this preference entry. Business records in MySQL are never affected."
        tone="danger"
        confirmLabel="Remove"
        isBusy={deleteMemoryMutation.isPending}
        onCancel={() => setDeleteTargetKey(null)}
        onConfirm={() => deleteTargetKey && deleteMemoryMutation.mutate(deleteTargetKey)}
      />
    </section>
  );
}
