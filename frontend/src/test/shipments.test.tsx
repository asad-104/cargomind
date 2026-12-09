import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Mock } from "vitest";
import { ApiError } from "../api/client";
import { setReviewer } from "../app/reviewer";
import { pauseExplanation, untilText, uploadErrorText, waitText } from "../app/shipments/labels";
import { ShipmentSheet } from "../app/shipments/ShipmentSheet";
import { ShipmentsList } from "../app/shipments/ShipmentsList";
import { ToastProvider } from "../components/Toast/Toast";

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(
    [
      { path: "/", element: node },
      { path: "/shipments/:id", element: <p>detail page</p> },
    ],
    { initialEntries: ["/"] },
  );
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

let fetchMock: Mock<(input: string, init?: RequestInit) => Promise<Response>>;
beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  window.localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Shipments labels", () => {
  it("explains upload rejections kindly from the API's error code", () => {
    const e415 = new ApiError(415, "unsupported_media_type", "Only PDF, PNG and JPEG");
    expect(uploadErrorText("a.txt", e415).title).toBe("a.txt is not a PDF, PNG or JPEG");
    const e409 = new ApiError(409, "duplicate_document", "Duplicate");
    expect(uploadErrorText("b.pdf", e409).title).toBe("b.pdf is already in this shipment");
    const e413 = new ApiError(413, "payload_too_large", "File exceeds the upload limit");
    expect(uploadErrorText("c.pdf", e413).text).toContain("File exceeds the upload limit");
  });

  it("explains pause reasons in plain words and never invents one", () => {
    expect(pauseExplanation("daily_quota_exhausted").title).toBe("Daily model limit reached");
    expect(pauseExplanation("model_unavailable").text).toContain("nothing has failed");
    expect(pauseExplanation("database_busy").text).toContain("nothing has failed");
    expect(pauseExplanation("storage_full").title).toBe("Disk full");
    expect(pauseExplanation("brand_new_reason").title).toBe("Brand new reason");
  });

  it("labels wait estimates as approximate", () => {
    expect(waitText(8)).toBe("about 10 s");
    expect(waitText(130)).toBe("about 2 min");
    const now = Date.parse("2026-11-19T08:00:00Z");
    expect(untilText("2026-11-19T08:00:30Z", now)).toBe("in under a minute");
    expect(untilText("2026-11-19T17:00:00Z", now)).toBe("in 9 hours");
  });
});

describe("ShipmentSheet", () => {
  it("refuses an empty name without calling the API", async () => {
    wrap(<ShipmentSheet open onClose={() => undefined} />);
    await userEvent.click(await screen.findByRole("button", { name: "Create shipment" }));
    expect(await screen.findByText("Enter a name for the shipment")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("creates the shipment and remembers the reviewer name in this browser", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        json(
          {
            id: "s1",
            name: "Rotterdam inbound",
            reference: null,
            notes: null,
            status: "open",
            created_at: "2026-11-18T10:00:00Z",
            updated_at: "2026-11-18T10:00:00Z",
          },
          201,
        ),
      ),
    );
    const created = vi.fn();
    wrap(<ShipmentSheet open onClose={() => undefined} onCreated={created} />);
    await userEvent.type(await screen.findByLabelText("Shipment name"), "  Rotterdam inbound ");
    await userEvent.type(screen.getByLabelText("Your name (reviewer)"), "Asad");
    await userEvent.click(screen.getByRole("button", { name: "Create shipment" }));
    await waitFor(() => {
      expect(created).toHaveBeenCalled();
    });
    const [url, init = {}] = fetchMock.mock.calls[0] ?? [""];
    expect(url).toBe("/api/v1/shipments");
    expect(JSON.parse(init.body as string)).toEqual({ name: "Rotterdam inbound" });
    expect(window.localStorage.getItem("cargomind.reviewer")).toBe("Asad");
  });
});

describe("ShipmentsList", () => {
  const summary = {
    id: "s1",
    name: "dev-02",
    reference: "dev-02",
    notes: null,
    status: "needs_review",
    created_at: "2026-11-18T10:00:00Z",
    updated_at: "2026-11-18T10:00:00Z",
    documents_total: 5,
    documents_by_status: { processed: 5 },
    exceptions_open: 12,
    last_activity_at: "2026-11-18T10:00:00Z",
    synthetic_example: true,
    approved_by: null,
    approved_at: null,
  };

  it("lists real summaries with the synthetic label and opens a row with Enter", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(json({ items: [summary], total: 1, limit: 200, offset: 0 })),
    );
    wrap(<ShipmentsList />);
    expect(await screen.findByText("Synthetic example")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    const row = screen.getAllByRole("row")[1];
    if (!row) throw new Error("no row");
    row.focus();
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByText("detail page")).toBeInTheDocument();
  });

  it("sends the status filter and search to the API", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(json({ items: [], total: 0, limit: 200, offset: 0 })),
    );
    wrap(<ShipmentsList />);
    await screen.findByText("No shipments yet");
    await userEvent.click(screen.getByRole("radio", { name: "Approved" }));
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((c) => c[0]);
      expect(urls.some((u) => u.includes("status=approved"))).toBe(true);
    });
    expect(await screen.findByText("No shipments match")).toBeInTheDocument();
  });

  it("shows the error state with the API code", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        json({ error: { code: "service_unavailable", message: "down", request_id: "r1" } }, 503),
      ),
    );
    wrap(<ShipmentsList />);
    expect(await screen.findByText("Shipments could not be loaded")).toBeInTheDocument();
    expect(screen.getByText(/HTTP 503 · service_unavailable/)).toBeInTheDocument();
  });
});

describe("reviewer name", () => {
  it("is stored per browser and cleared when blank", () => {
    setReviewer("  Asad ");
    expect(window.localStorage.getItem("cargomind.reviewer")).toBe("Asad");
    setReviewer("  ");
    expect(window.localStorage.getItem("cargomind.reviewer")).toBeNull();
  });
});
