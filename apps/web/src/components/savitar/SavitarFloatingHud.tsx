import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { SavitarReactorCore } from "@/components/savitar/SavitarReactorCore";
import { SavitarConfirmationCard } from "@/components/savitar/SavitarConfirmationCard";
import { dispatchSavitarCommand } from "@/components/savitar/SavitarCommandDispatcher";
import { assistantApi, type VoiceLanguage } from "@/lib/api/endpoints/assistantApi";
import { isAppClientError } from "@/lib/api/errorMapper";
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
import type { SavitarCoreState } from "@/types/savitar";

const STATE_DISPLAY_LABELS: Record<SavitarCoreState, { label: string; tone: "agent" | "warning" | "danger" | "neutral" | "success" }> = {
  idle: { label: "Ready", tone: "neutral" },
  listening: { label: "Listening", tone: "agent" },
  transcribing: { label: "Verify text", tone: "agent" },
  thinking: { label: "Checking", tone: "agent" },
  acting: { label: "Updating view", tone: "success" },
  speaking: { label: "Speaking", tone: "agent" },
  confirmation: { label: "Needs review", tone: "warning" },
  blocked: { label: "Stopped", tone: "danger" },
};

const WORKSPACE_CHIPS = [
  "Show overdue leads",
  "SUV leads without test drive",
  "Run my dealership summary",
];

const CUSTOMER_CHIPS = [
  "Browse available cars",
  "Compare saved cars",
  "Contact dealership staff",
];

interface SavitarFloatingHudProps {
  mode: "workspace" | "customer";
}

export function SavitarFloatingHud({ mode }: SavitarFloatingHudProps): ReactNode {
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const recognitionRef = useRef<RecognitionSession | null>(null);
  const micHandleRef = useRef<MicAmplitudeHandle | null>(null);
  const [micLevel, setMicLevel] = useState(0);

  const actor = useAuthSessionStore((s) => s.actor);
  const hasAiInvoke = useAuthSessionStore((s) => s.hasPermission("ai.invoke"));
  const reducedMotion = useWorkspaceUiStore((s) => s.reducedMotion);

  const {
    coreState,
    hudOpen,
    language,
    ttsEnabled,
    transcriptDraft,
    lastResponseText,
    pendingConfirmation,
    setCoreState,
    setHudOpen,
    toggleHud,
    setLanguage,
    setTtsEnabled,
    setTranscriptDraft,
    setResponse,
    setBlocked,
    setPendingConfirmation,
    setHighlight,
    resetInteraction,
  } = useSavitarStore();

  const speechAvailable = isSpeechRecognitionSupported();
  const stateBadge = STATE_DISPLAY_LABELS[coreState];

  // Global Ctrl+K / Cmd+K wake shortcut
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        toggleHud();
        window.setTimeout(() => inputRef.current?.focus(), 40);
      } else if (event.key === "Escape" && hudOpen) {
        setHudOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [hudOpen, setHudOpen, toggleHud]);

  // Poll live mic volume while listening
  useEffect(() => {
    if (coreState !== "listening") {
      setMicLevel(0);
      return;
    }
    let active = true;
    const timer = window.setInterval(() => {
      if (!active) return;
      setMicLevel(micHandleRef.current?.readLevel() ?? 0);
    }, 60);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [coreState]);

  const stopAllAudio = (): void => {
    recognitionRef.current?.abort();
    recognitionRef.current = null;
    micHandleRef.current?.stop();
    micHandleRef.current = null;
    cancelSpeech();
    setMicLevel(0);
  };

  useEffect(() => () => stopAllAudio(), []);

  const handleStop = (): void => {
    stopAllAudio();
    resetInteraction();
  };

  const speakIfEnabled = (text: string): void => {
    if (!ttsEnabled || !text.trim()) {
      setCoreState("idle");
      return;
    }
    const started = speakText({
      text,
      language,
      onStart: () => setCoreState("speaking"),
      onEnd: () => {
        if (useSavitarStore.getState().coreState === "speaking") {
          setCoreState("idle");
        }
      },
    });
    if (!started) setCoreState("idle");
  };

  const executeCustomerSandboxPrompt = (text: string): void => {
    const lower = text.toLowerCase();
    if (lower.includes("compare")) {
      navigate("/portal/vehicles");
      setResponse("Showing available showroom cars. Select 2 or 3 vehicles to compare.", "acting");
    } else if (lower.includes("contact") || lower.includes("support") || lower.includes("help")) {
      navigate("/portal/support");
      setResponse("Opened dealership support so you can message our team directly.", "acting");
    } else if (lower.includes("enquir")) {
      navigate("/portal/enquiries");
      setResponse("Showing your submitted dealership enquiries.", "acting");
    } else {
      navigate("/portal/vehicles");
      setResponse("Here are our inspected vehicles currently available at the showroom.", "idle");
    }
    speakIfEnabled(useSavitarStore.getState().lastResponseText);
  };

  const submitCommand = async (rawText: string): Promise<void> => {
    const cleaned = rawText.trim();
    if (!cleaned) return;
    stopAllAudio();
    setHudOpen(true);

    // Buyer Portal stays strictly sandboxed from staff ai.invoke endpoints.
    if (mode === "customer" || !hasAiInvoke) {
      if (mode === "customer") {
        executeCustomerSandboxPrompt(cleaned);
        return;
      }
      setBlocked("Your account does not have permission to use Agent Savitar.");
      return;
    }

    setCoreState("thinking");
    try {
      const response = await assistantApi.sendVoiceCommand({
        transcript: cleaned,
        corrected_transcript: cleaned,
        language,
        session_verified_by_token: true,
      });

      if (response.blocked_reason) {
        setBlocked(response.spoken_response_text || "Blocked by dealership safety rule.");
        return;
      }

      if (response.structured_command) {
        const outcome = dispatchSavitarCommand(response.structured_command, {
          navigate: (to) => navigate(to),
          refreshActiveView: () => void queryClient.invalidateQueries(),
          requireHumanConfirmation: (cmd, summary) => {
            setPendingConfirmation({ command: cmd, summary });
          },
          highlightField: (field, entityId) => setHighlight(field, entityId),
          cancelInteraction: handleStop,
          currentPath: `${location.pathname}${location.search}`,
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
      speakIfEnabled(response.spoken_response_text);
    } catch (caught) {
      if (isAppClientError(caught)) {
        setBlocked(caught.message);
      } else {
        setBlocked("Savitar could not process that request. Try again.");
      }
    }
  };

  const handleToggleMic = async (): Promise<void> => {
    if (coreState === "listening") {
      recognitionRef.current?.stop();
      micHandleRef.current?.stop();
      micHandleRef.current = null;
      setCoreState("transcribing");
      return;
    }
    stopAllAudio();
    setHudOpen(true);
    setCoreState("listening");
    micHandleRef.current = await startMicAmplitudeReader();
    const session = startSpeechRecognition({
      language,
      onTranscript: (text, isFinal) => {
        setTranscriptDraft(text);
        if (isFinal) {
          micHandleRef.current?.stop();
          micHandleRef.current = null;
          setCoreState("transcribing");
        }
      },
      onError: (msg) => {
        micHandleRef.current?.stop();
        micHandleRef.current = null;
        setBlocked(msg);
      },
      onEnd: () => {
        recognitionRef.current = null;
        micHandleRef.current?.stop();
        micHandleRef.current = null;
        if (useSavitarStore.getState().coreState === "listening") {
          setCoreState("transcribing");
        }
      },
    });
    if (!session) {
      micHandleRef.current?.stop();
      micHandleRef.current = null;
      setBlocked("Voice input is unavailable in this browser. Type your command below.");
      return;
    }
    recognitionRef.current = session;
  };

  const handleFormSubmit = (event: FormEvent): void => {
    event.preventDefault();
    void submitCommand(transcriptDraft);
  };

  const chips = mode === "customer" ? CUSTOMER_CHIPS : WORKSPACE_CHIPS;

  return (
    <div className="savitar-fab-anchor" aria-label="Agent Savitar assistant">
      {hudOpen ? (
        <section className="savitar-hud-popover" aria-label="Agent Savitar HUD">
          <header className="savitar-hud-head">
            <SavitarReactorCore
              state={coreState}
              size={46}
              reducedMotion={reducedMotion}
              micLevel={micLevel}
            />
            <div style={{ flex: 1, minWidth: 0 }}>
              <strong style={{ display: "block", font: "600 14px var(--font-family-display)" }}>
                {mode === "customer" ? "Showroom Assistant" : "Agent Savitar"}
              </strong>
              <small style={{ display: "block", fontSize: "11px", color: "#9BE7F8" }}>
                {stateBadge.label}
                {actor?.tenant_id ? ` · Dealership #${actor.tenant_id}` : ""}
              </small>
            </div>
            <button
              type="button"
              className="savitar-head-close"
              aria-label="Minimize Savitar HUD"
              onClick={() => setHudOpen(false)}
            >
              <Icon name="close" size={16} />
            </button>
          </header>

          <div className="savitar-hud-body">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
              <StatusBadge label={stateBadge.label} tone={stateBadge.tone} />
              <div style={{ display: "flex", gap: "6px", alignItems: "center" }}>
                <select
                  aria-label="Voice language"
                  className="savitar-lang-select"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as VoiceLanguage)}
                >
                  <option value="en-IN">en-IN</option>
                  <option value="hi-IN">hi-IN</option>
                  <option value="hinglish">Hinglish</option>
                </select>
                <button
                  type="button"
                  className="btn btn-sm"
                  style={{ minHeight: "30px", padding: "0 8px", fontSize: "12px" }}
                  aria-pressed={ttsEnabled}
                  aria-label={ttsEnabled ? "Mute voice replies" : "Enable voice replies"}
                  onClick={() => {
                    if (ttsEnabled) cancelSpeech();
                    setTtsEnabled(!ttsEnabled);
                  }}
                >
                  <Icon name="speak" size={14} />
                </button>
              </div>
            </div>

            {pendingConfirmation ? (
              <SavitarConfirmationCard
                command={pendingConfirmation.command}
                summary={pendingConfirmation.summary}
                onReview={() => {
                  const id = pendingConfirmation.command.entity_id;
                  setPendingConfirmation(null);
                  navigate(id ? `/workspace/leads?proposal=${id}` : "/workspace/leads");
                }}
                onCancel={handleStop}
              />
            ) : (
              <div
                className={`savitar-hud-bubble ${coreState === "blocked" ? "is-blocked" : ""}`}
                aria-live="polite"
              >
                {lastResponseText}
              </div>
            )}

            {coreState === "speaking" ? (
              <button type="button" className="btn btn-danger btn-sm" onClick={handleStop}>
                <Icon name="close" size={14} />
                Stop speaking
              </button>
            ) : null}

            <form className="savitar-input-row" onSubmit={handleFormSubmit}>
              <input
                ref={inputRef}
                type="text"
                className="field-input"
                style={{ minHeight: "38px", fontSize: "13px" }}
                placeholder={
                  mode === "customer"
                    ? "Ask about available cars…"
                    : "Type or edit voice transcript…"
                }
                value={transcriptDraft}
                onChange={(e) => setTranscriptDraft(e.target.value)}
              />
              {speechAvailable && mode === "workspace" ? (
                <button
                  type="button"
                  className={`btn btn-sm ${coreState === "listening" ? "btn-danger" : "btn-agent"}`}
                  style={{ minHeight: "38px", padding: "0 10px" }}
                  aria-pressed={coreState === "listening"}
                  aria-label={coreState === "listening" ? "Stop listening" : "Start voice input"}
                  onClick={() => void handleToggleMic()}
                >
                  <Icon name="voice" size={16} />
                </button>
              ) : null}
              <button
                type="submit"
                className="btn btn-primary btn-sm"
                style={{ minHeight: "38px", padding: "0 12px" }}
                disabled={!transcriptDraft.trim()}
                aria-label="Send command"
              >
                <Icon name="send" size={15} />
              </button>
            </form>

            <div className="savitar-chips">
              {chips.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  className="savitar-chip"
                  onClick={() => {
                    setTranscriptDraft(chip);
                    void submitCommand(chip);
                  }}
                >
                  {chip}
                </button>
              ))}
            </div>

            {mode === "workspace" ? (
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: "12px", paddingTop: "2px" }}>
                <span style={{ color: "var(--color-text-secondary)" }}>Proposes. You decide.</span>
                <button
                  type="button"
                  className="savitar-link-btn"
                  onClick={() => {
                    setHudOpen(false);
                    navigate("/workspace/savitar");
                  }}
                >
                  Open full studio
                </button>
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      <button
        type="button"
        className="savitar-fab-trigger"
        data-state={coreState}
        aria-expanded={hudOpen}
        aria-label={
          mode === "customer"
            ? "Open Showroom Assistant (Ctrl+K)"
            : "Open Agent Savitar (Ctrl+K)"
        }
        onClick={() => {
          toggleHud();
          if (!hudOpen) {
            window.setTimeout(() => inputRef.current?.focus(), 40);
          }
        }}
      >
        <SavitarReactorCore
          state={coreState}
          size={40}
          reducedMotion={reducedMotion}
          micLevel={micLevel}
        />
        <span className="savitar-fab-label">
          <strong>{mode === "customer" ? "Assistant" : "Savitar"}</strong>
          <small>{stateBadge.label} · Ctrl+K</small>
        </span>
      </button>
    </div>
  );
}
