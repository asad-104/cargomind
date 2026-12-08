import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import type { Field } from "../api/types";
import { locateInText } from "../app/inspection/DocumentPane";
import {
  fieldKind,
  fieldLabel,
  groupFields,
  validationBadge,
  withoutRedundantEmpty,
  worstReconciliation,
} from "../app/inspection/fieldModel";
import { Splitter } from "../components/Splitter/Splitter";

function field(path: string, extra: Partial<Field> = {}): Field {
  return {
    id: path,
    document_id: "d",
    page_number: 1,
    field_path: path,
    value: "v",
    value_kind: "ai_extracted",
    raw_value: "v",
    normalized_value: "v",
    human_value: null,
    uncertain: false,
    uncertain_reason: null,
    null_reason: null,
    source_excerpt: "v",
    excerpt_verified: true,
    excerpt_match_type: "verbatim",
    value_in_excerpt: true,
    schema_attempt: 1,
    validation_status: "not_validated",
    review_status: "unreviewed",
    reviewed_by: null,
    reviewed_at: null,
    provider: "gemini",
    model: "m",
    model_version: "m",
    prompt_version: "extract-v2",
    pipeline_version: "p",
    reconciliation: [],
    proposal_value: null,
    ...extra,
  };
}

describe("field grouping", () => {
  const fields = [
    field("line_items[1].quantity"),
    field("gross_weight"),
    field("shipper.address"),
    field("line_items[0].description"),
    field("invoice_number"),
    field("shipper.name"),
    field("container_numbers[1]"),
    field("container_numbers[0]"),
    field("line_items[0].quantity"),
    field("mystery_field"),
  ];

  it("groups like the document and orders parties name before address", () => {
    const g = groupFields(fields);
    expect(g.groups.map((x) => x.id)).toEqual([
      "document",
      "parties",
      "totals",
      "containers",
      "other",
    ]);
    expect(g.groups[1]?.fields.map((f) => f.field_path)).toEqual([
      "shipper.name",
      "shipper.address",
    ]);
    expect(g.groups[3]?.fields.map((f) => f.field_path)).toEqual([
      "container_numbers[0]",
      "container_numbers[1]",
    ]);
  });

  it("puts line items in a table with known columns first", () => {
    const g = groupFields(fields);
    expect(g.lines.columns).toEqual(["description", "quantity"]);
    expect(g.lines.rows.map((r) => r.index)).toEqual([0, 1]);
    // Keyboard order: groups first, then line cells row by row.
    expect(g.order.slice(-3).map((f) => f.field_path)).toEqual([
      "line_items[0].description",
      "line_items[0].quantity",
      "line_items[1].quantity",
    ]);
  });

  it("labels and kinds", () => {
    expect(fieldLabel("line_items[2].unit_price")).toBe("Line 3 · Unit price");
    expect(fieldLabel("container_numbers[0]")).toBe("Container 1");
    expect(fieldLabel("bl_number")).toBe("B/L number");
    expect(fieldKind("gross_weight")).toBe("weight");
    expect(fieldKind("consignee.name")).toBe("party");
    expect(fieldKind("line_items[0].line_total")).toBe("money");
  });

  it("shows the most important reconciliation status and only real rule outcomes", () => {
    const f = field("po_number", {
      reconciliation: [
        { result_id: "1", canonical_field: "po_number", status: "match" },
        { result_id: "2", canonical_field: "po_number", status: "mismatch" },
      ],
    });
    expect(worstReconciliation(f)?.label).toBe("Mismatch");
    expect(worstReconciliation(field("x"))).toBeNull();
    expect(validationBadge("not_applicable")).toBeNull();
    expect(validationBadge("failed")?.label).toBe("Rule failed");
  });
});

describe("page-text locator", () => {
  it("finds the excerpt across line breaks and case, or returns null", () => {
    const text = "Gross Weight:\n  520.0 KG\nNet";
    const at = locateInText(text, "gross weight: 520.0 kg");
    expect(at && text.slice(at[0], at[1])).toBe("Gross Weight:\n  520.0 KG");
    expect(locateInText(text, "521.0 kg")).toBeNull();
    expect(locateInText(text, "  ")).toBeNull();
  });
});

describe("Splitter", () => {
  function Harness() {
    const [w, setW] = useState(400);
    return (
      <>
        <Splitter label="Resize" value={w} min={320} max={480} onChange={setW} />
        <output>{w}</output>
      </>
    );
  }

  it("moves with the arrow keys and stops at its limits", async () => {
    render(<Harness />);
    const sep = screen.getByRole("separator", { name: "Resize" });
    sep.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByText("416")).toBeInTheDocument();
    await userEvent.keyboard("{End}");
    expect(screen.getByText("480")).toBeInTheDocument();
    await userEvent.keyboard("{Home}");
    expect(sep).toHaveAttribute("aria-valuenow", "320");
  });
});

describe("multi-page documents", () => {
  const empty = (path: string, page: number, extra: Partial<Field> = {}) =>
    field(path, { id: `${path}@${String(page)}`, page_number: page, value: null, ...extra });

  it("leaves out empty rows of a field stated on another page", () => {
    const kept = withoutRedundantEmpty([
      field("invoice_number"),
      empty("invoice_number", 2),
      empty("invoice_number", 3),
    ]).map((f) => f.id);
    expect(kept).toEqual(["invoice_number"]);
  });

  it("keeps one empty row for a field stated on no page", () => {
    const kept = withoutRedundantEmpty([empty("po_number", 1), empty("po_number", 2)]);
    expect(kept.map((f) => f.id)).toEqual(["po_number@1"]);
  });

  it("always keeps a row a person reviewed, even when empty", () => {
    const kept = withoutRedundantEmpty([
      field("currency"),
      empty("currency", 2, { review_status: "confirmed" }),
    ]);
    expect(kept).toHaveLength(2);
  });

  it("is applied before grouping", () => {
    const g = groupFields([field("invoice_number"), empty("invoice_number", 2)]);
    expect(g.order.map((f) => f.id)).toEqual(["invoice_number"]);
  });
});
