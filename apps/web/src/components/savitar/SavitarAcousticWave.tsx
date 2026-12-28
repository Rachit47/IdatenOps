import { useEffect, useRef, type ReactNode } from "react";
import type { SavitarCoreState } from "@/types/savitar";

interface SavitarAcousticWaveProps {
  state: SavitarCoreState;
  width?: number;
  height?: number;
  reducedMotion?: boolean;
}

function drawWave(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  state: SavitarCoreState,
  t: number,
): void {
  ctx.clearRect(0, 0, w, h);
  const mid = h / 2;
  const bars = 26;
  const gap = w / bars;
  const active = state === "speaking" || state === "acting" || state === "listening";
  const color =
    state === "acting"
      ? "#38E2C8"
      : state === "confirmation"
        ? "#F59E0B"
        : state === "blocked"
          ? "#F43F5E"
          : "#4CE3FA";

  for (let i = 0; i < bars; i += 1) {
    const edge = 1 - Math.abs((i - (bars - 1) / 2) / ((bars - 1) / 2));
    const amp = active
      ? (0.28 + 0.52 * Math.abs(Math.sin(t * 7.2 + i * 0.52) * Math.cos(t * 3.1 - i * 0.28))) * (0.35 + 0.65 * edge)
      : 0.12 + 0.08 * edge;
    const bh = Math.max(3, h * 0.86 * amp);
    const x = i * gap + gap / 2;
    ctx.beginPath();
    ctx.moveTo(x, mid - bh / 2);
    ctx.lineTo(x, mid + bh / 2);
    ctx.strokeStyle = i % 2 === 0 ? color : "#9CF0FF";
    ctx.lineWidth = 2.4;
    ctx.lineCap = "round";
    ctx.stroke();
  }
}

/**
 * 120px-wide live horizontal JARVIS harmonic audio-wave canvas for Form C (Acoustic Ribbon).
 */
export function SavitarAcousticWave({
  state,
  width = 120,
  height = 32,
  reducedMotion = false,
}: SavitarAcousticWaveProps): ReactNode {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const sysReduced =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (reducedMotion || sysReduced) {
      drawWave(ctx, width, height, state, 0.4);
      return;
    }

    let rafId = 0;
    const started = performance.now();
    const tick = (now: number): void => {
      if (document.hidden) {
        rafId = 0;
        return;
      }
      drawWave(ctx, width, height, state, (now - started) / 1000);
      rafId = window.requestAnimationFrame(tick);
    };
    const onVisibility = (): void => {
      if (document.hidden && rafId) {
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      } else if (!document.hidden && !rafId) {
        rafId = window.requestAnimationFrame(tick);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    rafId = window.requestAnimationFrame(tick);
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [state, width, height, reducedMotion]);

  return (
    <canvas
      ref={canvasRef}
      width={width}
      height={height}
      style={{ width, height, display: "block", flex: "none" }}
      aria-hidden="true"
    />
  );
}
