import type { ReactNode } from "react";

interface SkeletonTableProps {
  rows?: number;
  columns?: number;
}

export function SkeletonTable({ rows = 5, columns = 4 }: SkeletonTableProps): ReactNode {
  return (
    <div className="blueprint-card" aria-busy="true" aria-label="Loading records">
      <div style={{ display: "grid", gap: "14px" }}>
        {Array.from({ length: rows }).map((_, rowIndex) => (
          <div
            key={rowIndex}
            style={{
              display: "grid",
              gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
              gap: "12px",
            }}
          >
            {Array.from({ length: columns }).map((__, colIndex) => (
              <div key={colIndex} className="skeleton-row" />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
