import type { ReactNode } from "react";
import { Icon } from "@/components/icons/Icon";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";

export function ToastHost(): ReactNode {
  const toasts = useWorkspaceUiStore((state) => state.toasts);
  const dismissToast = useWorkspaceUiStore((state) => state.dismissToast);

  if (toasts.length === 0) return null;

  return (
    <div className="toast-host" aria-live="polite" aria-label="Notifications">
      {toasts.map((toast) => (
        <div key={toast.id} className="toast-item" data-tone={toast.tone} role="status">
          <div style={{ display: "grid", gap: "2px" }}>
            <strong>{toast.title}</strong>
            {toast.description ? (
              <span style={{ color: "var(--color-text-secondary)" }}>{toast.description}</span>
            ) : null}
            {toast.requestId ? (
              <span className="mono" style={{ fontSize: "11px", color: "var(--color-text-secondary)" }}>
                Ref: {toast.requestId}
              </span>
            ) : null}
          </div>
          <button
            type="button"
            className="btn btn-sm"
            style={{ minHeight: "28px", padding: "0 6px" }}
            aria-label="Dismiss notification"
            onClick={() => dismissToast(toast.id)}
          >
            <Icon name="close" size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}
