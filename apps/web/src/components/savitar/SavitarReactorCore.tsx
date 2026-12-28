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
  isHero: boolean,
): void {
  ctx.clearRect(0, 0, width, height);
  const cx = width / 2;
  const cy = height / 2;
  const R = width * 0.44;

  // Obsidian precision lens backing
  ctx.beginPath();
  ctx.arc(cx, cy, R * 1.08, 0, Math.PI * 2);
  const bg = ctx.createRadialGradient(cx, cy, R * 0.08, cx, cy, R * 1.08);
  bg.addColorStop(0, "#0B2738");
  bg.addColorStop(1, "#061722");
  ctx.fillStyle = bg;
  ctx.fill();

  const palette =
    state === "confirmation"
      ? { primary: "#F59E0B", secondary: "#FCD34D", core: "#F59E0B", glow: "rgba(245,158,11,0.34)" }
      : state === "blocked"
        ? { primary: "#F43F5E", secondary: "#B0223B", core: "#F43F5E", glow: "rgba(244,63,94,0.32)" }
        : state === "idle"
          ? { primary: "#1196B8", secondary: "#4E788B", core: "#0B6F8A", glow: "rgba(17,150,184,0.22)" }
          : state === "acting"
            ? { primary: "#38E2C8", secondary: "#22C55E", core: "#4CE3FA", glow: "rgba(56,226,200,0.32)" }
            : { primary: "#4CE3FA", secondary: "#1196B8", core: "#7FE0F5", glow: "rgba(76,227,250,0.28)" };

  // Calm breathing halo (idle) or state glow
  const haloPulse = state === "idle" ? 1 + 0.05 * Math.sin(time * 1.05) : 1;
  const halo = ctx.createRadialGradient(cx, cy, R * 0.25, cx, cy, R * 1.06 * haloPulse);
  halo.addColorStop(0, palette.glow);
  halo.addColorStop(1, "rgba(6,23,34,0)");
  ctx.fillStyle = halo;
  ctx.beginPath();
  ctx.arc(cx, cy, R * 1.06 * haloPulse, 0, Math.PI * 2);
  ctx.fill();

  // Automotive degree ticks (60 crisp ticks on hero/stage cores, 36 on mid cores)
  if (!isMini) {
    const tickCount = isHero ? 60 : 36;
    const tickDrift =
      state === "idle"
        ? time * 0.04
        : state === "thinking"
          ? time * 0.24
          : state === "speaking"
            ? time * 0.12
            : 0;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(tickDrift);
    for (let i = 0; i < tickCount; i += 1) {
      const a = (i / tickCount) * Math.PI * 2;
      const major = isHero ? i % 5 === 0 : i % 3 === 0;
      ctx.beginPath();
      ctx.moveTo(
        Math.cos(a) * (R * (major ? 0.89 : 0.94)),
        Math.sin(a) * (R * (major ? 0.89 : 0.94)),
      );
      ctx.lineTo(Math.cos(a) * R, Math.sin(a) * R);
      ctx.strokeStyle = major ? "rgba(189,242,255,0.52)" : "rgba(127,224,245,0.2)";
      ctx.lineWidth = major ? 1.8 : 1;
      ctx.stroke();
    }
    ctx.restore();
  }

  // Outer gyroscopic arcs (smoothly halted at 0 for confirmation / blocked)
  const outerSpeed =
    state === "idle"
      ? 0.04
      : state === "thinking"
        ? 0.92
        : state === "acting"
          ? 0.35
          : state === "speaking" || state === "listening"
            ? 0.28
            : 0;

  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(time * outerSpeed);
  ctx.strokeStyle = palette.primary;
  ctx.lineWidth = isMini ? 2 : 2.8;
  ctx.lineCap = "round";
  const segments = state === "confirmation" ? 4 : 3;
  for (let i = 0; i < segments; i += 1) {
    const start = (i * Math.PI * 2) / segments + 0.18;
    const end = ((i + 1) * Math.PI * 2) / segments - 0.18;
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.81, start, end);
    ctx.stroke();
  }
  ctx.restore();

  // Mid counter-rotating dashed orbital arc
  const midSpeed =
    state === "thinking"
      ? -1.35
      : state === "transcribing"
        ? -0.8
        : state === "idle"
          ? -0.04
          : state === "speaking"
            ? -0.42
            : 0;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(time * midSpeed);
  ctx.setLineDash(isMini ? [3, 4] : [5, 7]);
  ctx.strokeStyle = palette.secondary;
  ctx.lineWidth = isMini ? 1.3 : 1.9;
  ctx.beginPath();
  ctx.arc(0, 0, R * 0.65, 0, Math.PI * 2);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.restore();

  // Third inner gyroscopic arc for thinking mode
  if (state === "thinking") {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(time * 1.75);
    ctx.strokeStyle = "rgba(156,240,255,0.68)";
    ctx.lineWidth = isMini ? 1.4 : 2;
    ctx.lineCap = "round";
    for (let i = 0; i < 2; i += 1) {
      const start = i * Math.PI + 0.25;
      ctx.beginPath();
      ctx.arc(0, 0, R * 0.51, start, start + 1.15);
      ctx.stroke();
    }
    ctx.restore();

    // Orbiting telemetry dots
    for (let n = 0; n < 3; n += 1) {
      const na = time * (1.3 + n * 0.35) + n * 2.1;
      const nr = R * (0.37 + n * 0.08);
      ctx.beginPath();
      ctx.arc(cx + Math.cos(na) * nr, cy + Math.sin(na) * nr, isMini ? 2.2 : 3.4, 0, Math.PI * 2);
      ctx.fillStyle = palette.primary;
      ctx.fill();
    }
  }

  // State-specific acoustic or safety geometry
  if (state === "listening") {
    // Expanding cyan sonar rings
    for (let r = 0; r < 2; r += 1) {
      const phase = (time * 0.85 + r * 0.5) % 1;
      ctx.beginPath();
      ctx.arc(cx, cy, R * (0.34 + phase * 0.44), 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(76,227,250,${(1 - phase) * 0.42})`;
      ctx.lineWidth = 1.6;
      ctx.stroke();
    }
    const barCount = isMini ? 18 : 36;
    ctx.save();
    ctx.translate(cx, cy);
    for (let i = 0; i < barCount; i += 1) {
      const a = (i / barCount) * Math.PI * 2;
      const wave = Math.max(0.18, micLevel * 0.95 + 0.18 * Math.sin(time * 5 + i * 0.72));
      const inner = R * 0.42;
      const outer = inner + R * (isMini ? 0.18 : 0.23) * Math.max(0.1, wave);
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
      ctx.lineTo(Math.cos(a) * outer, Math.sin(a) * outer);
      ctx.strokeStyle = i % 2 === 0 ? palette.primary : "#9CF0FF";
      ctx.lineWidth = isMini ? 1.5 : 2.3;
      ctx.lineCap = "round";
      ctx.stroke();
    }
    ctx.restore();
  } else if (state === "speaking") {
    // Interlocking fluid wave rings + 40-bar harmonic spectrum
    ctx.save();
    ctx.translate(cx, cy);
    for (let ring = 0; ring < 2; ring += 1) {
      ctx.beginPath();
      const baseR = R * (0.34 + ring * 0.06);
      for (let step = 0; step <= 48; step += 1) {
        const ang = (step / 48) * Math.PI * 2;
        const amp = R * 0.032 * Math.sin(ang * 4 + time * (ring === 0 ? 5.2 : -4.1));
        const rr = baseR + amp;
        const px = Math.cos(ang) * rr;
        const py = Math.sin(ang) * rr;
        if (step === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.strokeStyle = ring === 0 ? "rgba(76,227,250,0.55)" : "rgba(156,240,255,0.34)";
      ctx.lineWidth = 1.4;
      ctx.stroke();
    }

    const barCount = isMini ? 18 : 40;
    for (let i = 0; i < barCount; i += 1) {
      const a = (i / barCount) * Math.PI * 2;
      const wave =
        0.3 +
        0.26 * Math.sin(time * 7.2 + i * 0.65) +
        0.16 * Math.cos(time * 3.8 - i * 0.35);
      const inner = R * 0.44;
      const outer = inner + R * (isMini ? 0.18 : 0.24) * Math.max(0.12, wave);
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
      ctx.lineTo(Math.cos(a) * outer, Math.sin(a) * outer);
      ctx.strokeStyle = i % 2 === 0 ? palette.primary : "#9CF0FF";
      ctx.lineWidth = isMini ? 1.5 : 2.3;
      ctx.lineCap = "round";
      ctx.stroke();
    }
    ctx.restore();
  } else if (state === "transcribing") {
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
    // Cardinal target-lock crosshairs (0° / 90° / 180° / 270°)
    ctx.save();
    ctx.translate(cx, cy);
    ctx.strokeStyle = "#38E2C8";
    ctx.lineWidth = isMini ? 1.8 : 2.4;
    for (let i = 0; i < 4; i += 1) {
      const a = (i * Math.PI) / 2;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * R * 0.38, Math.sin(a) * R * 0.38);
      ctx.lineTo(Math.cos(a) * R * 0.69, Math.sin(a) * R * 0.69);
      ctx.stroke();
    }
    ctx.restore();
  } else if (state === "confirmation") {
    // Locked 4-bracket amber shield
    ctx.save();
    ctx.translate(cx, cy);
    ctx.strokeStyle = "#FCD34D";
    ctx.lineWidth = isMini ? 2 : 3;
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
  const breathe =
    state === "idle"
      ? 1 + 0.08 * Math.sin(time * 1.05)
      : state === "speaking"
        ? 1 + 0.09 * Math.sin(time * 7.8)
        : 1;
  ctx.beginPath();
  ctx.arc(cx, cy, R * (state === "confirmation" ? 0.16 : 0.2) * breathe, 0, Math.PI * 2);
  ctx.fillStyle = "#061722";
  ctx.fill();
  ctx.lineWidth = isMini ? 1.8 : 2.4;
  ctx.strokeStyle = palette.primary;
  ctx.stroke();

  if (state === "confirmation") {
    const g = R * 0.065;
    ctx.fillStyle = palette.core;
    ctx.fillRect(cx - g * 1.25, cy - g * 1.2, g * 0.72, g * 2.4);
    ctx.fillRect(cx + g * 0.52, cy - g * 1.2, g * 0.72, g * 2.4);
  } else {
    ctx.beginPath();
    ctx.arc(cx, cy, R * 0.09 * breathe, 0, Math.PI * 2);
    ctx.fillStyle = palette.core;
    ctx.fill();
  }
}

/**
 * Reusable Retina HTML5 Canvas JARVIS Precision Core mounted across
 * Standby Pill, Expanded Command Stage, Co-Pilot Acoustic Ribbon, Studio, and Landing Page.
 * Pauses animation automatically when offscreen, tab-hidden, or under reduced-motion.
 */
export function SavitarReactorCore({
  state,
  size = 56,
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

    const isMini = size < 72;
    const isHero = size >= 96;
    const staticMode = reducedMotion || prefersSystemReducedMotion();
    if (staticMode) {
      drawReactorFrame(ctx, size, size, state, 0, 0.35, isMini, isHero);
      return;
    }

    let rafId = 0;
    let isVisible = true;
    const started = performance.now();

    const tick = (now: number): void => {
      if (!isVisible || document.hidden) {
        rafId = 0;
        return;
      }
      const elapsedSec = (now - started) / 1000;
      drawReactorFrame(ctx, size, size, state, elapsedSec, micRef.current, isMini, isHero);
      rafId = window.requestAnimationFrame(tick);
    };

    const startLoop = (): void => {
      if (!rafId && isVisible && !document.hidden) {
        rafId = window.requestAnimationFrame(tick);
      }
    };

    const stopLoop = (): void => {
      if (rafId) {
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      }
    };

    const onVisibility = (): void => {
      if (document.hidden) stopLoop();
      else startLoop();
    };

    let observer: IntersectionObserver | null = null;
    if (typeof IntersectionObserver !== "undefined") {
      observer = new IntersectionObserver(
        (entries) => {
          isVisible = entries.some((entry) => entry.isIntersecting);
          if (isVisible) startLoop();
          else stopLoop();
        },
        { threshold: 0.01 },
      );
      observer.observe(canvas);
    }

    document.addEventListener("visibilitychange", onVisibility);
    startLoop();

    return () => {
      stopLoop();
      observer?.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [size, state, reducedMotion]);

  return (
    <canvas
      ref={canvasRef}
      width={size}
      height={size}
      style={{ width: size, height: size, display: "block", borderRadius: "50%", flex: "none" }}
      className={className}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}
