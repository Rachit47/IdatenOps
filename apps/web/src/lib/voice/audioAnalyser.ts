export interface MicAmplitudeHandle {
  readLevel: () => number;
  stop: () => void;
}

/**
 * Optional Web Audio API microphone amplitude reader for live Savitar listening bars.
 * Falls back gracefully to 0 when unsupported or denied.
 */
export async function startMicAmplitudeReader(): Promise<MicAmplitudeHandle | null> {
  if (
    typeof navigator === "undefined" ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.getUserMedia !== "function"
  ) {
    return null;
  }

  let stream: MediaStream | null = null;
  let audioContext: AudioContext | null = null;

  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const AudioCtx =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) {
      stream.getTracks().forEach((track) => track.stop());
      return null;
    }
    audioContext = new AudioCtx();
    const source = audioContext.createMediaStreamSource(stream);
    const analyser = audioContext.createAnalyser();
    analyser.fftSize = 64;
    source.connect(analyser);

    const buffer = new Uint8Array(analyser.frequencyBinCount);

    return {
      readLevel: () => {
        analyser.getByteFrequencyData(buffer);
        let sum = 0;
        for (let i = 0; i < buffer.length; i += 1) {
          sum += buffer[i] ?? 0;
        }
        return buffer.length > 0 ? Math.min(1, sum / (buffer.length * 160)) : 0;
      },
      stop: () => {
        stream?.getTracks().forEach((track) => track.stop());
        if (audioContext && audioContext.state !== "closed") {
          void audioContext.close().catch(() => {});
        }
      },
    };
  } catch {
    stream?.getTracks().forEach((track) => track.stop());
    if (audioContext && audioContext.state !== "closed") {
      void audioContext.close().catch(() => {});
    }
    return null;
  }
}
