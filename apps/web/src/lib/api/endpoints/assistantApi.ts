import { apiRequest } from "@/lib/api/httpClient";
import type { StructuredUICommand } from "@/types/savitar";

export type VoiceLanguage = "en-IN" | "hi-IN" | "en-US" | "hinglish";

export interface VoiceCommandRequest {
  transcript: string;
  corrected_transcript?: string | null;
  language: VoiceLanguage;
  conversation_id?: string | null;
  session_verified_by_token?: boolean;
}

export interface VoiceCommandResponse {
  state: "listening" | "transcribing" | "thinking" | "acting" | "speaking" | "confirmation";
  effective_transcript: string;
  recognized_intent: string;
  structured_command: StructuredUICommand | null;
  spoken_response_text: string;
  evidence_references: string[];
  approval_required: boolean;
  workflow_status: string;
  blocked_reason: string | null;
}

export const assistantApi = {
  validateCommand(payload: Record<string, unknown>): Promise<StructuredUICommand> {
    return apiRequest<StructuredUICommand>("/api/v1/assistant/commands/validate", {
      method: "POST",
      body: payload,
    });
  },

  sendVoiceCommand(payload: VoiceCommandRequest): Promise<VoiceCommandResponse> {
    return apiRequest<VoiceCommandResponse>("/api/v1/assistant/voice-command", {
      method: "POST",
      body: payload,
    });
  },
};
