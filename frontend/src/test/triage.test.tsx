import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalState } from "../api/types";
import { blockerSummary } from "../app/review/Approval";
import { displayNormalized } from "../app/review/Evidence";
import { allowed } from "../app/review/ExceptionInspector";
import { canonicalLabel, fieldsLabel, headingFor, kindLabel } from "../app/review/labels";
import { Table } from "../components/Table/Table";

describe("exception lifecycle in the UI", () => {
  it("offers only the transitions the API allows (AC-37)", () => {
    expect(allowed("open")).toEqual(["start"]);
    expect(allowed("in_review")).toEqual(["resolve", "dismiss", "reopen"]);
    expect(allowed("resolved")).toEqual(["reopen"]);
    expect(allowed("dismissed")).toEqual(["reopen"]);
  });
});

describe("labels", () => {
  const rec = {
    kind: "reconciliation" as const,
    title: "Mismatch: gross_weight",
    fields: ["gross_weight"],
    page: null,
    rule_id: null,
  };
  it("names exceptions by what is wrong and with which field", () => {
    expect(kindLabel(rec)).toBe("Mismatch");
    expect(fieldsLabel(rec)).toBe("Gross weight");
    expect(headingFor(rec)).toBe("Mismatch: Gross weight");
    const rule = {
      kind: "validation" as const,
      title: "INV-TOT-001: Sum of line totals equals invoice total",
      fields: ["invoice_total", "line_items[0].line_total"],
      page: null,
      rule_id: "INV-TOT-001",
    };
    expect(kindLabel(rule)).toBe("Rule INV-TOT-001");
    expect(fieldsLabel(rule)).toBe("Invoice total +1");
    expect(headingFor(rule)).toBe(rule.title);
    const page = {
      kind: "page_failure" as const,
      title: "Extraction failed on page 2",
      fields: [],
      page: 2,
      rule_id: null,
    };
    expect(fieldsLabel(page)).toBe("Page 2");
    expect(canonicalLabel("shipper")).toBe("Shipper");
  });

  it("says that normalized weights are kilograms, and nothing else", () => {
    expect(displayNormalized("gross_weight", "6588.8")).toBe("6588.8 kg");
    expect(displayNormalized("po_number", "po83628")).toBe("po83628");
    expect(displayNormalized("gross_weight", null)).toBeNull();
  });

  it("summarises every approval blocker", () => {
    const state = {
      blockers: [
        { code: "open_exceptions", items: [{}, {}] },
        { code: "source_changed", items: [{}] },
        { code: "documents_not_ready", items: [{}] },
      ],
    } as unknown as ApprovalState;
    expect(blockerSummary(state)).toBe(
      "2 open exceptions · 1 condition no longer present · 1 document not ready",
    );
  });
});

describe("Table selection and extra keys", () => {
  type Row = { id: string; name: string };
  const rows: Row[] = [
    { id: "a", name: "Alpha" },
    { id: "b", name: "Beta" },
  ];

  function Harness({ onKey }: { onKey: (key: string, row: Row) => void }) {
    const [current, setCurrent] = useState<string | null>(null);
    return (
      <Table
        label="Rows"
        columns={[{ key: "name", header: "Name", render: (r) => r.name }]}
        rows={rows}
        rowId={(r) => r.id}
        currentId={current}
        onRowFocus={(r) => {
          setCurrent(r.id);
        }}
        onRowKey={(e, r) => {
          if (e.key !== "s") return false;
          onKey(e.key, r);
          return true;
        }}
      />
    );
  }

  it("selection follows focus, and triage keys reach the focused row", async () => {
    const onKey = vi.fn();
    render(<Harness onKey={onKey} />);
    const [first, second] = screen.getAllByRole("row").slice(1);
    act(() => {
      first?.focus();
    });
    expect(first).toHaveAttribute("aria-current", "true");
    await userEvent.keyboard("{ArrowDown}");
    expect(second).toHaveAttribute("aria-current", "true");
    expect(first).not.toHaveAttribute("aria-current");
    await userEvent.keyboard("s");
    expect(onKey).toHaveBeenCalledWith("s", rows[1]);
    // Modified keys (e.g. ⌘S) are not triage keys.
    await userEvent.keyboard("{Meta>}s{/Meta}");
    expect(onKey).toHaveBeenCalledTimes(1);
  });
});
