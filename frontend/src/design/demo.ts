/**
 * DEMO DATA — fake values for gallery layout only. Never used outside /design (dev builds).
 * Every place that renders it shows a visible "Demo data" label.
 */
import type { Status } from "../tokens/tokens";

export type DemoShipment = {
  id: string;
  name: string;
  docs: number;
  exceptions: number;
  gross: number;
  status: Status;
  updated: string;
};

const NAMES = [
  "Hinges and gaskets — Rotterdam",
  "LED panels — Hamburg",
  "Cotton apparel — Felixstowe, partial delivery with two consignees and a split bill of lading",
  "Ceramic mugs — Antwerp",
  "Copper wire — Valencia",
  "Ball bearings — Gdansk",
  "Garden hoses — Savannah",
  "Solar cells — Los Angeles",
  "PVC pipe — Busan",
  "Brass valves — Singapore",
  "Nylon rope — Chennai",
  "Desk lamps — Ningbo",
];
const STATUS: Status[] = [
  "review",
  "validated",
  "mismatch",
  "resolved",
  "extracted",
  "confirmed",
  "failed",
  "paused",
];

export const DEMO_SHIPMENTS: DemoShipment[] = NAMES.map((name, i) => ({
  id: `DEMO-${String(1040 + i)}`,
  name,
  docs: 3 + (i % 4),
  exceptions: (i * 7) % 5,
  gross: 1250.5 + i * 1987.25,
  status: STATUS[i % STATUS.length] ?? "review",
  updated: `2026-11-${String(10 + (i % 8)).padStart(2, "0")}`,
}));

export const DEMO_FIELDS = [
  { label: "Invoice number", value: "INV-2026-0417", kind: "validated" as const, page: 1 },
  { label: "Consignee", value: "Demo Supply Ltd", kind: "human" as const, page: 1 },
  { label: "Gross weight", value: "12,480.5 kg", kind: "ai" as const, page: 2 },
  { label: "Net weight", value: "12,610.0 kg", kind: "uncertain" as const, page: 2 },
  { label: "Container", value: "MSCU 123456-5", kind: "validated" as const, page: 1 },
  { label: "Port of discharge", value: null, kind: "ai" as const, page: 2 },
];

export const DEMO_PAGE_LINES = [
  "COMMERCIAL INVOICE",
  "Invoice No.: INV-2026-0417        Date: 2026-11-02",
  "Shipper: Demo Trading Co.        Consignee: Demo Supply Ltd",
  "Port of Loading: Demo Port A     Container: MSCU 123456-5",
  "",
  "Description              Qty      Unit price      Amount",
  "Hinge assembly 40 mm     250      4.20            1,050.00",
  "Rubber gasket 25 mm       40      1.85               74.00",
  "",
  "Gross Weight: 12,480.5 kg       Net Weight: 12,610.0 kg",
];
