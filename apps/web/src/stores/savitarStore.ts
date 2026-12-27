import { create } from "zustand";
import type { VoiceLanguage } from "@/lib/api/endpoints/assistantApi";
import type {
  AssistantStreamEvent,
  AssistantStreamEventType,
  SavitarCoreState,
  StructuredUICommand,
} from "@/types/savitar";

export function mapStreamEventToCoreState(
  eventType: AssistantStreamEventType,
): SavitarCoreState {
  switch (eventType) {
    case "run_started":
    case "intent_identified":
    case "plan_created":
    case "step_started":
    case "tool_started":
    case "tool_completed":
    case "evidence_found":
      return "thinking";
    case "navigation_requested":
      return "acting";
    case "proposal_created":
    case "approval_required":
      return "confirmation";
    case "decision_ready":
    case "action_executed":
    case "run_completed":
      return "speaking";
    case "run_failed":
      return "blocked";
  }
}

interface PendingHumanConfirmation {
  command: StructuredUICommand;
  summary: string;
}

interface SavitarState {
  coreState: SavitarCoreState;
  hudOpen: boolean;
  language: VoiceLanguage;
  ttsEnabled: boolean;
  transcriptDraft: string;
  lastResponseText: string;
  blockedReason: string | null;
  activeRunUuid: string | null;
  lastSequence: number;
  streamEvents: AssistantStreamEvent[];
  pendingConfirmation: PendingHumanConfirmation | null;
  highlightedField: string | null;
  highlightedEntityId: number | null;
  setCoreState: (state: SavitarCoreState) => void;
  setHudOpen: (open: boolean) => void;
  toggleHud: () => void;
  setLanguage: (language: VoiceLanguage) => void;
  setTtsEnabled: (enabled: boolean) => void;
  setTranscriptDraft: (text: string) => void;
  setResponse: (text: string, state?: SavitarCoreState) => void;
  setBlocked: (reason: string) => void;
  setPendingConfirmation: (pending: PendingHumanConfirmation | null) => void;
  setHighlight: (field: string | null, entityId?: number | null) => void;
  startRunStream: (runUuid: string) => void;
  appendStreamEvent: (event: AssistantStreamEvent) => void;
  resetInteraction: () => void;
}

export const useSavitarStore = create<SavitarState>((set) => ({
  coreState: "idle",
  hudOpen: false,
  language: "en-IN",
  ttsEnabled: true,
  transcriptDraft: "",
  lastResponseText:
    "Ask by voice or type a command. Savitar checks dealership records, navigates views, and pauses for your approval.",
  blockedReason: null,
  activeRunUuid: null,
  lastSequence: 0,
  streamEvents: [],
  pendingConfirmation: null,
  highlightedField: null,
  highlightedEntityId: null,

  setCoreState: (coreState) => set({ coreState }),
  setHudOpen: (hudOpen) => set({ hudOpen }),
  toggleHud: () => set((state) => ({ hudOpen: !state.hudOpen })),
  setLanguage: (language) => set({ language }),
  setTtsEnabled: (ttsEnabled) => set({ ttsEnabled }),
  setTranscriptDraft: (transcriptDraft) => set({ transcriptDraft }),

  setResponse: (lastResponseText, state) =>
    set((prev) => ({
      lastResponseText,
      blockedReason: null,
      coreState: state ?? prev.coreState,
    })),

  setBlocked: (blockedReason) =>
    set({
      coreState: "blocked",
      blockedReason,
      lastResponseText: blockedReason,
      pendingConfirmation: null,
    }),

  setPendingConfirmation: (pendingConfirmation) =>
    set({
      pendingConfirmation,
      coreState: pendingConfirmation ? "confirmation" : "idle",
    }),

  setHighlight: (highlightedField, entityId = null) =>
    set({ highlightedField, highlightedEntityId: entityId }),

  startRunStream: (activeRunUuid) =>
    set({
      activeRunUuid,
      lastSequence: 0,
      streamEvents: [],
      coreState: "thinking",
      blockedReason: null,
    }),

  appendStreamEvent: (event) =>
    set((state) => {
      if (event.sequence <= state.lastSequence) return state;
      return {
        lastSequence: event.sequence,
        streamEvents: [...state.streamEvents.slice(-49), event],
        coreState: mapStreamEventToCoreState(event.event_type),
        lastResponseText: event.summary,
      };
    }),

  resetInteraction: () =>
    set({
      coreState: "idle",
      blockedReason: null,
      pendingConfirmation: null,
      highlightedField: null,
      highlightedEntityId: null,
    }),
}));
