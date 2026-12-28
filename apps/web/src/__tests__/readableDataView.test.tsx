import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { KeyValueList, StateDiffTable } from "@/components/ui/ReadableDataView";

describe("ReadableDataView", () => {
  it("renders before/after state changes as a human-readable table", () => {
    const view = render(
      <StateDiffTable
        before={{ is_published: false, inspection_status: "needs_review" }}
        after={{ is_published: true, inspection_status: "passed" }}
      />,
    );
    expect(view.getByText("Published to buyer portal")).toBeInTheDocument();
    expect(view.getByText("No")).toBeInTheDocument();
    expect(view.getByText("Yes")).toBeInTheDocument();
    expect(view.getByText("needs_review")).toBeInTheDocument();
    expect(view.getByText("passed")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain("{");
  });

  it("renders key-value details cleanly without raw JSON braces", () => {
    const view = render(
      <KeyValueList data={{ stock_number: "STK-42", asking_price: "850000" }} />,
    );
    expect(view.getByText("Stock number")).toBeInTheDocument();
    expect(view.getByText("STK-42")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain("{");
  });
});
