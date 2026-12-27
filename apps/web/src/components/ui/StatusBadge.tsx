import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/icons/Icon";

export type BadgeTone =
  | "info"
  | "success"
  | "warning"
  | "danger"
  | "overdue"
  | "agent"
  | "checkedout"
  | "neutral";

const TONE_STYLE: Record<BadgeTone, { color: string; background: string }> = {
  info: {
    color: "var(--color-status-info-fg)",
    background: "var(--color-status-info-tint)",
  },
  success: {
    color: "var(--color-status-success-fg)",
    background: "var(--color-status-success-tint)",
  },
  warning: {
    color: "var(--color-status-pending-fg)",
    background: "var(--color-status-pending-tint)",
  },
  danger: {
    color: "var(--color-status-failed-fg)",
    background: "var(--color-status-failed-tint)",
  },
  overdue: {
    color: "var(--color-status-overdue-fg)",
    background: "var(--color-status-overdue-tint)",
  },
  agent: {
    color: "var(--color-status-agent-text-strong)",
    background: "var(--color-status-agent-tint)",
  },
  checkedout: {
    color: "var(--color-status-checkedout-fg)",
    background: "var(--color-status-checkedout-tint)",
  },
  neutral: {
    color: "var(--color-status-stale-fg)",
    background: "var(--color-status-stale-tint)",
  },
};

interface StatusBadgeProps {
  label: string;
  tone?: BadgeTone;
  icon?: IconName;
}

export function StatusBadge({
  label,
  tone = "neutral",
  icon,
}: StatusBadgeProps): ReactNode {
  return (
    <span className="status-badge" style={TONE_STYLE[tone]}>
      {icon ? <Icon name={icon} size={14} /> : null}
      {label}
    </span>
  );
}
