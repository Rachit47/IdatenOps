import type { ReactNode } from "react";

export type AmbientScene = "hero" | "dealership" | "savitar" | "safety" | "buyer";

interface BlueprintAmbientFieldProps {
  scene?: AmbientScene;
  reducedMotion?: boolean;
}

/**
 * Minimalistic abstract blueprint backdrop with hairline orbital arcs,
 * subtle grid intersection pulses, and scroll-driven mood washes.
 * Strictly GPU-composited and frozen under reduced-motion preferences.
 */
export function BlueprintAmbientField({
  scene = "hero",
  reducedMotion = false,
}: BlueprintAmbientFieldProps): ReactNode {
  return (
    <div
      className="ambient-field"
      data-scene={scene}
      data-reduced-motion={reducedMotion ? "true" : undefined}
      aria-hidden="true"
    >
      <div className="ambient-wash ambient-wash-1" />
      <div className="ambient-wash ambient-wash-2" />
      <div className="ambient-wash ambient-wash-3" />

      <svg
        className="ambient-orbital-svg"
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        fill="none"
      >
        <g className="ambient-arc-a">
          <circle
            cx="1180"
            cy="220"
            r="390"
            stroke="#1B4FD6"
            strokeOpacity="0.1"
            strokeWidth="1"
            strokeDasharray="12 18"
          />
          <circle
            cx="1180"
            cy="220"
            r="300"
            stroke="#1196B8"
            strokeOpacity="0.08"
            strokeWidth="1"
            strokeDasharray="6 14"
          />
        </g>
        <g className="ambient-arc-b">
          <circle
            cx="240"
            cy="720"
            r="420"
            stroke="#1196B8"
            strokeOpacity="0.09"
            strokeWidth="1"
            strokeDasharray="18 22"
          />
        </g>
      </svg>

      <span className="ambient-pulse ambient-pulse-1" />
      <span className="ambient-pulse ambient-pulse-2" />
      <span className="ambient-pulse ambient-pulse-3" />
    </div>
  );
}
