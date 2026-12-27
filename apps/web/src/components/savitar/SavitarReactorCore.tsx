import { useEffect, useRef, type ReactNode } from "react";
import type { SavitarCoreState } from "@/types/savitar";

interface SavitarReactorCoreProps {
  state: SavitarCoreState;
  size?: number;
  reducedMotion?: boolean;
  micLevel?: number;
  className?: string;
  label?: string;
}

function prefersSystemReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function drawReactorFrame(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  state: SavitarCoreState,
  time: number,
  micLevel: number,
  isMini: boolean,
): void {
  ctx.clearRect(0, 0, width, height);
  const cx = width / 2;
  const cy = height / 2;
  const R = width * 0.44;

  // Obsidian lens backing matching 16-agent-savitar-jarvis-hud.html
  ctx.beginPath();
  ctx.arc(cx, cy, R * 1.08, 0, Math.PI * 2);
  const bg = ctx.createRadialGradient(cx, cy, R * 0.1, cx, cy, R * 1.08);
  bg.addColorStop(0, "#0B2738");
  bg.addColorStop(1, "#061722");
  ctx.fillStyle = bg;
  ctx.fill();

  const palette =
    state === "confirmation"
      ? { primary: "#F59E0B", secondary: "#FCD34D", core: "#F59E0B" }
      : state === "blocked"
        ? { primary: "#F43F5E", secondary: "#B0223B", core: "#F43F5E" }
        : state === "idle"
          ? { primary: "#1196B8", secondary: "#4E788B", core: "#0B6F8A" }
          : state === "acting"
            ? { primary: "#4CE3FA", secondary: "#22C55E", core: "#4CE3FA" }
            : { primary: "#4CE3FA", secondary: "#1196B8", core: "#7FE0F5" };

  // Automotive degree ticks
  if (!isMini) {
    ctx.save();
    ctx.translate(cx, cy);
    for (let i = 0; i < 36; i += 1) {
      const a = (i / 36) * Math.PI * 2;
      const major = i % 3 === 0;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * (R * (major ? 0.91 : 0.95)), Math.sin(a) * (R * (major ? 0.91 : 0.95)));
      ctx.lineTo(Math.cos(a) * R, Math.sin(a) * R);
      ctx.strokeStyle = major ? "rgba(189,242,255,0.45)" : "rgba(127,224,245,0.18)";
      ctx.lineWidth = major ? 1.6 : 1;
      ctx.stroke();
    }
    ctx.restore();
  }

  // Outer rotating gyroscopic ring (halted for confirmation/blocked)
  const outerSpeed =
    state === "idle"
      ? 0.04
      : state === "thinking"
        ? 0.75
        : state === "acting"
          ? 0.35
          : state === "speaking" || state === "listening"
            ? 0.25
            : 0;

  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(time * outerSpeed);
  ctx.strokeStyle = palette.primary;
  ctx.lineWidth = isMini ? 2 : 2.6;
  ctx.lineCap = "round";
  const segments = state === "confirmation" ? 4 : 3;
  for (let i = 0; i < segments; i += 1) {
    const start = (i * Math.PI * 2) / segments + 0.16;
    const end = ((i + 1) * Math.PI * 2) / segments - 0.16;
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.82, start, end);
    ctx.stroke();
  }
  ctx.restore();

  // Counter-rotating dashed orbital ring
  const midSpeed =
    state === "thinking" ? -1.15 : state === "transcribing" ? -0.8 : state === "idle" ? -0.06 : 0;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(time * midSpeed);
  ctx.setLineDash(isMini ? [3, 4] : [5, 7]);
  ctx.strokeStyle = palette.secondary;
  ctx.lineWidth = isMini ? 1.3 : 1.8;
  ctx.beginPath();
  ctx.arc(0, 0, R * 0.64, 0, Math.PI * 2);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.restore();

  // State-specific acoustic or safety geometry
  if (state === "listening" || state === "speaking") {
    const barCount = state === "speaking" ? (isMini ? 16 : 40) : isMini ? 16 : 36;
    ctx.save();
    ctx.translate(cx, cy);
    for (let i = 0; i < barCount; i += 1) {
      const a = (i / barCount) * Math.PI * 2;
      const wave =
        state === "listening"
          ? Math.max(0.18, micLevel * 0.95 + 0.18 * Math.sin(time * 5 + i * 0.8))
          : 0.28 + 0.24 * Math.sin(time * 6.4 + i * 0.65) + 0.14 * Math.cos(time * 3.7 - i * 0.35);
      const inner = R * 0.44;
      const outer = inner + R * (isMini ? 0.18 : 0.22) * Math.max(0.08, wave);
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
      ctx.lineTo(Math.cos(a) * outer, Math.sin(a) * outer);
      ctx.strokeStyle = palette.primary;
      ctx.lineWidth = isMini ? 1.5 : 2.1;
      ctx.lineCap = "round";
      ctx.stroke();
    }
    ctx.restore();
  } else if (state === "transcribing") {
    // Focused horizontal scanning waveform
    const span = R * 0.68;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.beginPath();
    for (let x = -span; x <= span; x += 3) {
      const y = Math.sin(x * 0.12 + time * 6) * R * 0.08 * (1 - Math.abs(x) / span);
      if (x === -span) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = "#7FE0F5";
    ctx.lineWidth = isMini ? 1.8 : 2.4;
    ctx.stroke();
    ctx.restore();
  } else if (state === "acting") {
    // Cardinal target-lock crosshairs (0 / 90 / 180 / 270)
    ctx.save();
    ctx.translate(cx, cy);
    ctx.strokeStyle = "#22C55E";
    ctx.lineWidth = isMini ? 1.8 : 2.2;
    for (let i = 0; i < 4; i += 1) {
      const a = (i * Math.PI) / 2;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * R * 0.42, Math.sin(a) * R * 0.42);
      ctx.lineTo(Math.cos(a) * R * 0.68, Math.sin(a) * R * 0.68);
      ctx.stroke();
    }
    ctx.restore();
  } else if (state === "confirmation") {
    // Locked 4-bracket amber shield
    ctx.save();
    ctx.translate(cx, cy);
    ctx.strokeStyle = "#FCD34D";
    ctx.lineWidth = isMini ? 2 : 2.8;
    const d = R * 0.34;
    const arm = R * 0.13;
    for (const [sx, sy] of [
      [-1, -1],
      [1, -1],
      [1, 1],
      [-1, 1],
    ] as const) {
      ctx.beginPath();
      ctx.moveTo(sx * d, sy * (d - arm));
      ctx.lineTo(sx * d, sy * d);
      ctx.lineTo(sx * (d - arm), sy * d);
      ctx.stroke();
    }
    ctx.restore();
  } else if (state === "blocked") {
    // Crimson hard-stop X
    const arm = R * 0.22;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.strokeStyle = "#F43F5E";
    ctx.lineWidth = isMini ? 2.4 : 3.2;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(-arm, -arm);
    ctx.lineTo(arm, arm);
    ctx.moveTo(arm, -arm);
    ctx.lineTo(-arm, arm);
    ctx.stroke();
    ctx.restore();
  }

  // Glowing inner core
  const breathe = state === "idle" ? 1 + 0.08 * Math.sin(time * 1.05) : 1;
  ctx.beginPath();
  ctx.arc(cx, cy, R * (state === "confirmation" ? 0.17 : 0.2) * breathe, 0, Math.PI * 2);
  ctx.fillStyle = palette.core;
  ctx.fill();
}

/**
 * Reusable 60Hz JARVIS Precision Core mounted across Floating Orb, Compact HUD,
 * Full Savitar Studio, and Customer Portal Assistant.
 */
export function SavitarReactorCore({
  state,
  size = 44,
  reducedMotion = false,
  micLevel = 0,
  className,
  label,
}: SavitarReactorCoreProps): ReactNode {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const micRef = useRef(micLevel);
  micRef.current = micLevel;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(size * dpr);
    canvas.height = Math.round(size * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const staticMode = reducedMotion || prefersSystemReducedMotion();
    if (staticMode) {
      drawReactorFrame(ctx, size, size, state, 0, 0.35, size < 96);
      return;
    }

    let rafId = 0;
    const started = performance.now();
    const tick = (now: number): void => {
      const elapsedSec = (now - started) / 1000;
      drawReactorFrame(ctx, size, size, state, elapsedSec, micRef.current, size < 96);
      rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [size, state, reducedMotion]);

  return (
    <canvas
      ref={canvasRef}
      width={size}
      height={size}
      style={{ width: size, height: size, display: "block", borderRadius: "50%" }}
      className={className}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}
