import { Component, type ErrorInfo, type ReactNode } from "react";

interface BoundaryProps {
  children: ReactNode;
}

interface BoundaryState {
  hasError: boolean;
}

export class AppErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { hasError: false };

  static getDerivedStateFromError(): BoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    if (import.meta.env.DEV) {
      console.error("[IdatenOps UI Boundary]", error, info.componentStack);
    }
  }

  render(): ReactNode {
    if (!this.state.hasError) {
      return this.props.children;
    }
    return (
      <main style={{ maxWidth: "560px", margin: "80px auto", padding: "0 20px" }}>
        <section className="blueprint-card" style={{ display: "grid", gap: "12px" }}>
          <h1 style={{ margin: 0, font: "700 24px/1.25 var(--font-family-display)" }}>
            Something went wrong displaying this view
          </h1>
          <p style={{ margin: 0, color: "var(--color-text-secondary)" }}>
            No business records were changed. Reload the page to continue safely.
          </p>
          <div>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => window.location.reload()}
            >
              Reload application
            </button>
          </div>
        </section>
      </main>
    );
  }
}
