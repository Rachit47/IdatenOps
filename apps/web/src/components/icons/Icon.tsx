import type { ReactNode } from "react";

export type IconName =
  | "voice"
  | "speak"
  | "tenant-shield"
  | "channel"
  | "policy"
  | "owner"
  | "kill-switch"
  | "mcp"
  | "memory"
  | "command"
  | "portal"
  | "publish"
  | "media"
  | "reschedule"
  | "private-note"
  | "verified-doc"
  | "metrics"
  | "team"
  | "gauge"
  | "review"
  | "trace"
  | "ledger"
  | "car"
  | "key"
  | "check"
  | "close"
  | "minus"
  | "clock"
  | "hourglass"
  | "warning"
  | "info"
  | "blocked"
  | "unknown"
  | "search"
  | "filter"
  | "refresh"
  | "arrow-right"
  | "chevron-down"
  | "external"
  | "calendar"
  | "copy"
  | "plus"
  | "lock"
  | "shield-check"
  | "pin"
  | "buyer"
  | "upload"
  | "send"
  | "bell"
  | "heart"
  | "trash"
  | "odometer"
  | "fuel"
  | "gearbox"
  | "steering"
  | "proposal"
  | "tool"
  | "branch"
  | "bay"
  | "logout";

interface IconProps {
  name: IconName;
  size?: number;
  className?: string;
  label?: string;
}

export function Icon({ name, size = 18, className, label }: IconProps): ReactNode {
  const classes = className ? `ui-icon ${className}` : "ui-icon";
  return (
    <svg
      className={classes}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <use href={`#icon-${name}`} />
    </svg>
  );
}

interface BrandMarkProps {
  brand: "idatenops" | "savitar";
  size?: number;
  label?: string;
}

export function BrandMark({ brand, size = 36, label }: BrandMarkProps): ReactNode {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      style={{ flex: "none" }}
    >
      <use href={`#brand-${brand}`} />
    </svg>
  );
}
