import type { ReactNode } from "react";
import { Icon } from "@/components/icons/Icon";
import type { StructuredUICommand } from "@/types/savitar";

interface SavitarConfirmationCardProps {
  command: StructuredUICommand;
  summary: string;
  onReview: () => void;
  onCancel: () => void;
}

export function SavitarConfirmationCard({
  command,
  summary,
  onReview,
  onCancel,
}: SavitarConfirmationCardProps): ReactNode {
  const isReject = command.command === "REJECT_PROPOSAL";
  return (
    <div className="savitar-confirmation-card" role="alertdialog" aria-label="Human confirmation required">
      <div style={{ display: "flex", gap: "8px", alignItems: "center", fontWeight: 600 }}>
        <Icon name="lock" size={16} />
        <span>Human decision required</span>
      </div>
      <p style={{ margin: 0, fontSize: "13px", lineHeight: 1.45 }}>{summary}</p>
      <small style={{ fontSize: "11px", opacity: 0.88 }}>
        Voice commands never approve or reject proposals directly.
      </small>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "8px" }}>
        <button type="button" className={isReject ? "btn btn-danger btn-sm" : "btn btn-primary btn-sm"} onClick={onReview}>
          {isReject ? "Review rejection" : "Review & approve"}
        </button>
        <button type="button" className="btn btn-sm" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}
