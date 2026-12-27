import type { ReactNode } from "react";
import { Icon } from "@/components/icons/Icon";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "primary" | "danger" | "agent";
  isBusy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  children?: ReactNode;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  tone = "primary",
  isBusy = false,
  onConfirm,
  onCancel,
  children,
}: ConfirmDialogProps): ReactNode {
  if (!open) return null;

  const confirmClass =
    tone === "danger"
      ? "btn btn-danger"
      : tone === "agent"
        ? "btn btn-agent"
        : "btn btn-primary";

  return (
    <div
      className="dialog-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
    >
      <div className="dialog-panel">
        <div style={{ display: "flex", justifyContent: "space-between", gap: "12px", alignItems: "center" }}>
          <h2 id="confirm-dialog-title" style={{ margin: 0, font: "700 18px/1.3 var(--font-family-display)" }}>
            {title}
          </h2>
          <button type="button" className="btn btn-sm" aria-label="Close dialog" onClick={onCancel} disabled={isBusy}>
            <Icon name="close" size={16} />
          </button>
        </div>
        <p style={{ margin: 0, color: "var(--color-text-secondary)", fontSize: "14px" }}>
          {description}
        </p>
        {children}
        <div className="dialog-actions">
          <button type="button" className="btn" onClick={onCancel} disabled={isBusy}>
            {cancelLabel}
          </button>
          <button type="button" className={confirmClass} onClick={onConfirm} disabled={isBusy}>
            {isBusy ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
