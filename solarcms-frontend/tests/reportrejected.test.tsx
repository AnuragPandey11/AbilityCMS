/**
 * A report's preview marks a value that arrived and was rejected.
 *
 * A custom report shows such a value where its row has nothing accepted (the
 * user's decision, 27 Dec 2026): an empty cell read as data the platform had
 * lost. Unmarked, it would read as a measurement — so the mark is the rule.
 */

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ReportTable } from "@/api/schemas";
import { ReportTableSchema } from "@/api/schemas";
import { ReportPreview } from "@/dashboards/reports/ReportPreview";

function table(rejected?: ReportTable["rejected"]): ReportTable {
  return {
    kind: "custom",
    title: "Custom report",
    plant: { id: 1, code: "UNIT1", name: "Unit 1", timezone: "Asia/Kolkata" },
    period: "today",
    first_day: "2026-12-27",
    last_day: "2026-12-27",
    start: "2026-12-26T18:30:00Z",
    end: "2026-12-27T06:30:00Z",
    source_tier: "agg_1m",
    columns: [
      { key: "time", label: "Time", kind: "datetime", unit: "", digits: 1 },
      { key: "c0", label: "INVERTER_1 · Efficiency", kind: "number", unit: "%", digits: 2 },
    ],
    rows: [
      { time: "2026-12-27T02:04:00+05:30", c0: 98.4 },
      { time: "2026-12-27T02:05:00+05:30", c0: -1 },
      { time: "2026-12-27T02:06:00+05:30", c0: null },
    ],
    flags: [],
    ...(rejected ? { rejected } : {}),
    notes: [],
    truncated: false,
    generated_at: "2026-12-27T06:30:00Z",
  };
}

function show(report: ReportTable): void {
  render(
    <ReportPreview
      table={report}
      loading={false}
      fetching={false}
      stale={false}
      error={null}
      retry={() => undefined}
      waitingForRange={false}
    />,
  );
}

describe("a rejected value in a report", () => {
  it("is shown as it arrived, with the mark, and says why", () => {
    show(table([{ row: 1, key: "c0" }]));
    const cell = screen.getByText("-1.00 *");
    expect(cell).toHaveAttribute("title", expect.stringContaining("rejected"));
  });

  it("leaves every other cell as it was", () => {
    show(table([{ row: 1, key: "c0" }]));
    expect(screen.getByText("98.40")).toBeInTheDocument();
    const last = screen.getByText("27-12-2026 02:06:00").closest("tr")!;
    expect(within(last).getByText("—")).toBeInTheDocument();
  });

  it("marks nothing when the server names nothing", () => {
    show(table());
    expect(screen.getByText("-1.00")).toBeInTheDocument();
    expect(screen.queryByText(/\*/)).not.toBeInTheDocument();
  });

  it("parses a response from a server built before the field", () => {
    const older: Record<string, unknown> = { ...table([{ row: 1, key: "c0" }]) };
    delete older.rejected;
    expect(ReportTableSchema.parse(older).rejected).toBeUndefined();
  });
});
