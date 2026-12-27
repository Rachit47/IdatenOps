import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/icons/Icon";

interface EmptyStateProps {
  icon?: IconName;
  title: string;
  description: string;
  action?: ReactNode;
}

export function EmptyState({
  icon = "info",
  title,
  description,
  action,
}: EmptyStateProps): ReactNode {
  return (
    <div
      className="blueprint-card"
      style={{
        textAlign: "center",
        padding: "36px 24px",
        display: "grid",
        justifyItems: "center",
        gap: "10px",
      }}
    >
      <div
        style={{
          width: "44px",
          height: "44px",
          borderRadius: "12px",
          background: "var(--color-bg-sunken)",
          color: "var(--color-text-secondary)",
          display: "grid",
          placeItems: "center",
        }}
      >
        <Icon name={icon} size={22} />
      </div>
      <h3 style={{ margin: 0, font: "600 16px/1.35 var(--font-family-display)" }}>{title}</h3>
      <p style={{ margin: 0, maxWidth: "48ch", color: "var(--color-text-secondary)", fontSize: "14px" }}>
        {description}
      </p>
      {action ? <div style={{ marginTop: "6px" }}>{action}</div> : null}
    </div>
  );
}
