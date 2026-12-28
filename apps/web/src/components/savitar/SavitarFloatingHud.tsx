import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/icons/Icon";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { SavitarAcousticWave } from "@/components/savitar/SavitarAcousticWave";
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

type HudForm = "standby" | "expanded" | "ribbon";

const STATE_DISPLAY_LABELS: Record<
  SavitarCoreState,
  { label: string; tone: "agent" | "warning" | "danger" | "neutral" | "success" }
> = {
  idle: { label: "Standby", tone: "neutral" },
  listening: { label: "Listening", tone: "agent" },
  transcribing: { label: "Check text", tone: "agent" },
  thinking: { label: "Checking", tone: "agent" },
  acting: { label: "Updating screen", tone: "success" },
  speaking: { label: "Speaking", tone: "agent" },
  confirmation: { label: "Needs approval", tone: "warning" },
  blocked: { label: "Stopped", tone: "danger" },
};

const WORKSPACE_CHIPS = [
  "Show SUV leads without a test drive",
  "Check Rachit's booking",
  "Today's summary",
];

const CUSTOMER_CHIPS = [
  "Browse available cars",
  "Compare saved cars",
  "Contact dealership staff",
];

interface SavitarFloatingHudProps {
  mode: "workspace" | "customer";
}

/**
 * Adaptive 3-Form Morphing Agent Savitar anchored at bottom-right:
 *  - Form A (standby): Compact pill with 56px live reactor core
 *  - Form B (expanded): 400px HUD with 180x180 Obsidian Precision Stage
 *  - Form C (ribbon): 360x68 Active Co-Pilot Acoustic Ribbon while acting/speaking
 */
export function SavitarFloatingHud({ mode }: SavitarFloatingHudProps): ReactNode {
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const recognitionRef = useRef<RecognitionSession | null>(null);
  const micHandleRef = useRef<MicAmplitudeHandle | null>(null);
  const [micLevel, setMicLevel] = useState(0);
  const [isCompactRibbon, setIsCompactRibbon] = useState(false);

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

  // Confirmation or blocked states always expand to Form B so safety gates are never hidden.
  const activeForm: HudForm = !hudOpen
    ? "standby"
    : coreState === "confirmation" || coreState === "blocked" || !isCompactRibbon
      ? "expanded"
      : "ribbon";

  // Global Ctrl+K / Cmd+K wake shortcut
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setIsCompactRibbon(false);
        toggleHud();
        window.setTimeout(() => inputRef.current?.focus(), 40);
      } else if (event.key === "Escape" && hudOpen) {
        setIsCompactRibbon(false);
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
    setIsCompactRibbon(false);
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
    let reply = "Here are our inspected vehicles currently available at the showroom.";
    if (lower.includes("compare")) {
      navigate("/portal/vehicles");
      reply = "Showing available cars. Pick 2 or 3 vehicles to compare.";
    } else if (lower.includes("contact") || lower.includes("support") || lower.includes("help")) {
      navigate("/portal/support");
      reply = "Opened showroom support so you can message our team directly.";
    } else if (lower.includes("enquir")) {
      navigate("/portal/enquiries");
      reply = "Showing your submitted enquiries.";
    } else {
      navigate("/portal/vehicles");
    }
    setResponse(reply, "acting");
    setIsCompactRibbon(true);
    speakIfEnabled(reply);
  };

  const submitCommand = async (rawText: string): Promise<void> => {
    const cleaned = rawText.trim();
    if (!cleaned) return;
    stopAllAudio();
    setHudOpen(true);
    setIsCompactRibbon(false);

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
        setBlocked(response.spoken_response_text || "Blocked by a dealership safety rule.");
        return;
      }

      let dispatchedUiCommand = false;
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
          setIsCompactRibbon(false);
          setResponse(response.spoken_response_text || outcome.summary, "confirmation");
          return;
        }
        dispatchedUiCommand = outcome.status === "executed";
      }

      setResponse(response.spoken_response_text, "acting");
      if (dispatchedUiCommand) {
        // Auto-morph into Form C Acoustic Ribbon so staff watch the workspace update live.
        setIsCompactRibbon(true);
      }
      speakIfEnabled(response.spoken_response_text);
    } catch (caught) {
      if (isAppClientError(caught)) {
        setBlocked(caught.message);
      } else {
        setBlocked("Savitar could not handle that request. Try again.");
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
    setIsCompactRibbon(false);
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
      setBlocked("Voice input isn't available in this browser. Type your request below.");
      return;
    }
    recognitionRef.current = session;
  };

  const handleFormSubmit = (event: FormEvent): void => {
    event.preventDefault();
    void submitCommand(transcriptDraft);
  };

  const chips = mode === "customer" ? CUSTOMER_CHIPS : WORKSPACE_CHIPS;
  const title = mode === "customer" ? "Showroom Assistant" : "Agent Savitar";

  return (
    <div
      className="savitar-fab-anchor"
      data-form={activeForm}
      aria-label={`${title} assistant`}
    >
      {/* Form B: Expanded JARVIS Command Stage (400px with 180x180 Obsidian Precision Stage) */}
      {activeForm === "expanded" ? (
        <section className="savitar-hud-stage-card" aria-label={`${title} command stage`}>
          <header className="savitar-obsidian-stage">
            <div className="savitar-stage-top">
              <div>
                <strong style={{ display: "block", font: "600 14px var(--font-family-display)" }}>
                  {title}
                </strong>
                <small style={{ display: "block", fontSize: "11px", color: "#9BE7F8" }}>
                  {stateBadge.label}
                  {actor?.tenant_id ? ` · Dealership #${actor.tenant_id}` : ""}
                </small>
              </div>
              <div style={{ display: "flex", gap: "6px" }}>
                {coreState === "acting" || coreState === "speaking" ? (
                  <button
                    type="button"
                    className="savitar-head-close"
                    aria-label="Compact to acoustic ribbon"
                    onClick={() => setIsCompactRibbon(true)}
                  >
                    <Icon name="minus" size={15} />
                  </button>
                ) : null}
                <button
                  type="button"
                  className="savitar-head-close"
                  aria-label="Minimize Savitar"
                  onClick={() => {
                    setIsCompactRibbon(false);
                    setHudOpen(false);
                  }}
                >
                  <Icon name="close" size={16} />
                </button>
              </div>
            </div>

            <div className="savitar-stage-orb-wrap">
              <SavitarReactorCore
                state={coreState}
                size={180}
                reducedMotion={reducedMotion}
                micLevel={micLevel}
                label={`${title} status: ${stateBadge.label}`}
              />
            </div>

            <div className="savitar-stage-controls">
              <StatusBadge label={stateBadge.label} tone={stateBadge.tone} />
              <div style={{ display: "flex", gap: "6px", alignItems: "center" }}>
                <select
                  aria-label="Voice language"
                  className="savitar-stage-lang"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as VoiceLanguage)}
                >
                  <option value="en-IN">en-IN</option>
                  <option value="hinglish">Hinglish</option>
                  <option value="hi-IN">hi-IN</option>
                </select>
                <button
                  type="button"
                  className="savitar-head-close"
                  style={{ width: "30px", height: "30px" }}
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
          </header>

          <div className="savitar-hud-body">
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

            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              {coreState === "speaking" ? (
                <button type="button" className="btn btn-danger btn-sm" onClick={handleStop}>
                  <Icon name="close" size={14} />
                  Stop speaking
                </button>
              ) : null}
              {lastResponseText && coreState === "idle" ? (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => speakIfEnabled(lastResponseText)}
                >
                  <Icon name="speak" size={14} />
                  Replay
                </button>
              ) : null}
            </div>

            <form className="savitar-input-row" onSubmit={handleFormSubmit}>
              <input
                ref={inputRef}
                type="text"
                className="field-input"
                style={{ minHeight: "38px", fontSize: "13px" }}
                placeholder={
                  mode === "customer"
                    ? "Ask about available cars…"
                    : "Edit transcript or type a request…"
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
                <span style={{ color: "var(--color-text-secondary)" }}>Savitar drafts. You approve.</span>
                <button
                  type="button"
                  className="savitar-link-btn"
                  onClick={() => {
                    setHudOpen(false);
                    setIsCompactRibbon(false);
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

      {/* Form C: Active Co-Pilot Acoustic Ribbon (360px x 68px while acting/speaking) */}
      {activeForm === "ribbon" ? (
        <section className="savitar-acoustic-ribbon" aria-label={`${title} active ribbon`}>
          <SavitarReactorCore
            state={coreState}
            size={54}
            reducedMotion={reducedMotion}
            micLevel={micLevel}
          />
          <div className="savitar-ribbon-mid">
            <SavitarAcousticWave
              state={coreState}
              width={120}
              height={26}
              reducedMotion={reducedMotion}
            />
            <span className="savitar-ribbon-caption" aria-live="polite">
              {lastResponseText}
            </span>
          </div>
          <div className="savitar-ribbon-actions">
            <button
              type="button"
              className="savitar-head-close"
              aria-label="Expand Savitar"
              onClick={() => setIsCompactRibbon(false)}
            >
              <Icon name="arrow-right" size={14} />
            </button>
            <button
              type="button"
              className="savitar-head-close"
              aria-label="Stop Savitar"
              onClick={handleStop}
            >
              <Icon name="close" size={14} />
            </button>
          </div>
        </section>
      ) : null}

      {/* Form A: Standby Pill (56px live reactor core) */}
      {activeForm === "standby" ? (
        <button
          type="button"
          className="savitar-fab-trigger"
          data-state={coreState}
          aria-expanded={false}
          aria-label={`Open ${title} (Ctrl+K)`}
          onClick={() => {
            setIsCompactRibbon(false);
            setHudOpen(true);
            window.setTimeout(() => inputRef.current?.focus(), 40);
          }}
        >
          <SavitarReactorCore
            state={coreState}
            size={56}
            reducedMotion={reducedMotion}
            micLevel={micLevel}
          />
          <span className="savitar-fab-label">
            <strong>{title}</strong>
            <small>Speak or press Ctrl+K</small>
          </span>
        </button>
      ) : null}
    </div>
  );
}
