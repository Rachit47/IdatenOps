import type { VoiceLanguage } from "@/lib/api/endpoints/assistantApi";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  0?: SpeechRecognitionAlternativeLike;
  isFinal: boolean;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null;
}

export function isSpeechRecognitionSupported(): boolean {
  return getSpeechRecognitionCtor() !== null;
}

export function isSpeechSynthesisSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

function toBcp47Language(language: VoiceLanguage): string {
  if (language === "hi-IN") return "hi-IN";
  if (language === "en-US") return "en-US";
  // Hinglish works best with Indian English acoustic hints in Chrome/Edge Web Speech.
  return "en-IN";
}

export interface RecognitionSession {
  stop: () => void;
  abort: () => void;
}

export function startSpeechRecognition(options: {
  language: VoiceLanguage;
  onTranscript: (text: string, isFinal: boolean) => void;
  onError: (message: string) => void;
  onEnd: () => void;
}): RecognitionSession | null {
  const Ctor = getSpeechRecognitionCtor();
  if (!Ctor) return null;

  const recognition = new Ctor();
  recognition.lang = toBcp47Language(options.language);
  recognition.interimResults = true;
  recognition.maxAlternatives = 1;
  recognition.continuous = false;

  recognition.onresult = (event) => {
    const parts: string[] = [];
    let allFinal = true;
    for (let i = 0; i < event.results.length; i += 1) {
      const result = event.results[i];
      if (!result) continue;
      if (!result.isFinal) allFinal = false;
      const text = result[0]?.transcript;
      if (text) parts.push(text);
    }
    const merged = parts.join(" ").trim();
    if (merged) {
      options.onTranscript(merged, allFinal);
    }
  };

  recognition.onerror = (event) => {
    const code = event.error ?? "unknown";
    if (code === "not-allowed" || code === "service-not-allowed") {
      options.onError("Microphone permission denied. You can type your command instead.");
    } else if (code === "no-speech") {
      options.onError("No speech detected. Try again or type your command.");
    } else if (code !== "aborted") {
      options.onError("Voice recognition stopped unexpectedly. You can edit or type your request.");
    }
  };

  recognition.onend = () => options.onEnd();
  recognition.start();

  return {
    stop: () => {
      try {
        recognition.stop();
      } catch {
        // Ignore double-stop errors.
      }
    },
    abort: () => {
      try {
        recognition.abort();
      } catch {
        // Ignore abort errors.
      }
    },
  };
}

export function speakText(options: {
  text: string;
  language: VoiceLanguage;
  onStart?: () => void;
  onEnd?: () => void;
}): boolean {
  if (!isSpeechSynthesisSupported() || !options.text.trim()) {
    options.onEnd?.();
    return false;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(options.text);
    const targetLang = toBcp47Language(options.language);
    utterance.lang = targetLang;
    utterance.rate = 1.02;
    const voices = window.speechSynthesis.getVoices();
    const preferred =
      voices.find((voice) => voice.lang === targetLang) ??
      voices.find((voice) => voice.lang.startsWith("en-IN")) ??
      voices.find((voice) => voice.lang.startsWith("en"));
    if (preferred) utterance.voice = preferred;
    utterance.onstart = () => options.onStart?.();
    utterance.onend = () => options.onEnd?.();
    utterance.onerror = () => options.onEnd?.();
    window.speechSynthesis.speak(utterance);
    return true;
  } catch {
    options.onEnd?.();
    return false;
  }
}

export function cancelSpeech(): void {
  if (!isSpeechSynthesisSupported()) return;
  try {
    window.speechSynthesis.cancel();
  } catch {
    // Ignore cancel errors.
  }
}
