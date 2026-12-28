import { useState, type ReactNode } from "react";
import { Icon } from "@/components/icons/Icon";
import type { AppClientError } from "@/types/api";

interface ErrorBannerProps {
  error: AppClientError | null | undefined;
  onRetry?: () => void;
  fallbackTitle?: string;
  showFieldErrors?: boolean;
}

function formatFieldLabel(field: string): string {
  const spaced = field.replace(/[_.]+/g, " ").trim();
  return spaced ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : "Field";
}

export function ErrorBanner({
  error,
  onRetry,
  fallbackTitle,
  showFieldErrors = true,
}: ErrorBannerProps): ReactNode {
  const [copied, setCopied] = useState(false);
  if (!error) return null;

  const isWarning = error.status === 429 || error.status === 409;
  const variantClass = isWarning ? "alert-banner-warning" : "alert-banner-error";

  const handleCopyRequestId = async (): Promise<void> => {
    if (!error.requestId || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(error.requestId);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be blocked in insecure contexts.
    }
  };

  return (
    <div className={`alert-banner ${variantClass}`} role="alert">
      <div style={{ display: "flex", gap: "10px", alignItems: "flex-start", flex: "1 1 260px" }}>
        <Icon name={isWarning ? "warning" : "blocked"} size={18} />
        <div>
          <strong style={{ display: "block" }}>{fallbackTitle ?? error.title}</strong>
          <span>{error.message}</span>
          {showFieldErrors && error.fieldErrors.length > 0 ? (
            <ul style={{ margin: "6px 0 0", paddingLeft: "18px", fontSize: "13px" }}>
              {error.fieldErrors.map((issue, idx) => (
                <li key={`${issue.field}-${idx}`}>
                  <strong>{formatFieldLabel(issue.field)}:</strong> {issue.message}
                </li>
              ))}
            </ul>
          ) : null}
          {error.requestId ? (
            <div style={{ marginTop: "6px", fontSize: "12px", display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
              <span className="mono">Ref: {error.requestId}</span>
              <button
                type="button"
                className="btn btn-sm"
                style={{ minHeight: "28px", padding: "0 8px", fontSize: "12px" }}
                onClick={() => void handleCopyRequestId()}
              >
                <Icon name="copy" size={13} />
                {copied ? "Copied" : "Copy ID"}
              </button>
            </div>
          ) : null}
        </div>
      </div>
      {onRetry ? (
        <button type="button" className="btn btn-sm" onClick={onRetry}>
          <Icon name="refresh" size={14} />
          Try again
        </button>
      ) : null}
    </div>
  );
}
