import type { ReactNode } from "react";

export type VehicleBodyCategory = "hatchback" | "sedan" | "suv" | "muv";

const NORMALIZED_BODY_MAP: Record<string, VehicleBodyCategory> = {
  hatchback: "hatchback",
  hatch: "hatchback",
  sedan: "sedan",
  suv: "suv",
  crossover: "suv",
  muv: "muv",
  mpv: "muv",
};

export function resolveVehicleBodyCategory(bodyType?: string | null): VehicleBodyCategory {
  if (!bodyType) return "sedan";
  return NORMALIZED_BODY_MAP[bodyType.trim().toLowerCase()] ?? "sedan";
}

interface VehicleSilhouetteProps {
  bodyType?: string | null;
  color?: string;
  className?: string;
  label?: string;
}

export function VehicleSilhouette({
  bodyType,
  color = "var(--color-blue-700)",
  className,
  label,
}: VehicleSilhouetteProps): ReactNode {
  const category = resolveVehicleBodyCategory(bodyType);
  const classes = className ? `vehicle-silhouette ${className}` : "vehicle-silhouette";
  return (
    <svg
      className={classes}
      viewBox="0 0 244 96"
      style={{ color, width: "100%", height: "auto", minWidth: "64px", display: "block" }}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <use href={`#vehicle-${category}`} />
    </svg>
  );
}
