import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { createMemoryRouter, MemoryRouter, RouterProvider } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { Button } from "../components/Button/Button";
import { CommandPalette } from "../components/CommandPalette/CommandPalette";
import type { Target } from "../components/CommandPalette/CommandPalette";
import { Dialog } from "../components/Dialog/Dialog";
import { SegmentedControl } from "../components/SegmentedControl/SegmentedControl";
import { Table } from "../components/Table/Table";
import type { Column } from "../components/Table/Table";
import { Tabs } from "../components/Tabs/Tabs";
import { ToastProvider, useToast } from "../components/Toast/Toast";
import { THEME_KEY, ThemeProvider, useTheme } from "../theme/theme";

type Row = { id: string; name: string; n: number };
const rows: Row[] = [
  { id: "a", name: "Alpha", n: 1 },
  { id: "b", name: "Beta", n: 2 },
  { id: "c", name: "Gamma", n: 3 },
];
const columns: Column<Row>[] = [
  { key: "name", header: "Name", render: (r) => r.name },
  { key: "n", header: "N", numeric: true, render: (r) => r.n },
];

function TableHarness({ onActivate }: { onActivate: (r: Row) => void }) {
  const [selected, setSelected] = useState(new Set<string>());
  return (
    <MemoryRouter>
      <Table
        label="Rows"
        columns={columns}
        rows={rows}
        rowId={(r) => r.id}
        selectable
        selected={selected}
        onSelectedChange={setSelected}
        onActivate={onActivate}
      />
    </MemoryRouter>
  );
}

describe("Table keyboard navigation", () => {
  it("moves with arrows/Home/End, selects with Space, activates with Enter", async () => {
    const user = userEvent.setup();
    const onActivate = vi.fn();
    render(<TableHarness onActivate={onActivate} />);
    const grid = screen.getByRole("grid", { name: "Rows" });
    const bodyRows = within(grid).getAllByRole("row").slice(1);
    expect(bodyRows.map((r) => r.tabIndex)).toEqual([0, -1, -1]); // one tab stop

    await user.tab(); // header checkbox
    await user.tab(); // first row
    expect(bodyRows[0]).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(bodyRows[1]).toHaveFocus();
    await user.keyboard(" ");
    expect(bodyRows[1]).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{End}");
    expect(bodyRows[2]).toHaveFocus();
    await user.keyboard("{Home}");
    expect(bodyRows[0]).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(onActivate).toHaveBeenCalledWith(rows[0]);
    await user.keyboard("{ArrowUp}");
    expect(bodyRows[0]).toHaveFocus(); // clamped at the top
  });

  it("select-all checks every row and shows indeterminate for a partial selection", async () => {
    const user = userEvent.setup();
    render(<TableHarness onActivate={() => undefined} />);
    const all = screen.getByRole("checkbox", { name: "Select all rows" });
    await user.click(all);
    for (const r of screen.getAllByRole("row").slice(1))
      expect(r).toHaveAttribute("aria-selected", "true");
    await user.click(screen.getByRole("checkbox", { name: "Select row 1" }));
    expect((all as HTMLInputElement).indeterminate).toBe(true);
  });
});

describe("Tabs", () => {
  function Harness() {
    const [value, setValue] = useState("a");
    return (
      <Tabs
        label="Doc"
        value={value}
        onChange={setValue}
        items={[
          { id: "a", label: "Fields", content: <p>fields panel</p> },
          { id: "b", label: "Exceptions", content: <p>exceptions panel</p> },
          { id: "c", label: "Raw", disabled: true, content: <p>raw</p> },
        ]}
      />
    );
  }

  it("arrow keys move selection, skip disabled tabs and wrap", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const [fields, exceptions] = screen.getAllByRole("tab");
    if (!fields || !exceptions) throw new Error("tabs not rendered");
    await user.click(fields);
    await user.keyboard("{ArrowRight}");
    expect(exceptions).toHaveAttribute("aria-selected", "true");
    expect(exceptions).toHaveFocus();
    expect(screen.getByRole("tabpanel")).toHaveTextContent("exceptions panel");
    await user.keyboard("{ArrowRight}"); // disabled tab skipped, wraps to first
    expect(fields).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{End}");
    expect(exceptions).toHaveAttribute("aria-selected", "true");
  });
});

describe("Dialog", () => {
  function Harness() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <Button
          onClick={() => {
            setOpen(true);
          }}
        >
          Open
        </Button>
        <Dialog
          open={open}
          onClose={() => {
            setOpen(false);
          }}
          title="Confirm"
          footer={
            <>
              <Button>Cancel</Button>
              <Button data-autofocus>OK</Button>
            </>
          }
        />
      </>
    );
  }

  it("moves focus in, traps Tab, closes on Escape and returns focus", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "Open" });
    await user.click(opener);
    const dialog = await screen.findByRole("dialog", { name: "Confirm" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    // The app behind recedes while the modal is open (global.css scales #root)
    expect(document.documentElement.dataset.modal).toBe("open");
    expect(screen.getByRole("button", { name: "OK" })).toHaveFocus();
    await user.tab(); // last → first (Close)
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
    await user.tab({ shift: true }); // first → last
    expect(screen.getByRole("button", { name: "OK" })).toHaveFocus();
    await user.keyboard("{Escape}");
    await vi.waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(opener).toHaveFocus();
    expect(document.documentElement.dataset.modal).toBeUndefined();
  });
});

describe("SegmentedControl", () => {
  function Harness() {
    const [value, setValue] = useState("fields");
    return (
      <SegmentedControl
        label="Panel view"
        value={value}
        onChange={setValue}
        items={[
          { id: "fields", label: "Fields" },
          { id: "evidence", label: "Evidence", disabled: true },
          { id: "audit", label: "Audit" },
        ]}
      />
    );
  }

  it("is a radiogroup with one tab stop; arrows skip disabled and wrap", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const group = screen.getByRole("radiogroup", { name: "Panel view" });
    const fields = within(group).getByRole("radio", { name: "Fields" });
    const audit = within(group).getByRole("radio", { name: "Audit" });
    expect(fields).toHaveAttribute("aria-checked", "true");
    expect(audit).toHaveAttribute("tabindex", "-1");
    await user.tab();
    expect(fields).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    expect(audit).toHaveFocus();
    expect(audit).toHaveAttribute("aria-checked", "true");
    expect(fields).toHaveAttribute("aria-checked", "false");
    await user.keyboard("{ArrowRight}");
    expect(fields).toHaveFocus();
    await user.click(audit);
    expect(audit).toHaveAttribute("aria-checked", "true");
  });
});

describe("Toast", () => {
  function Trigger() {
    const { show } = useToast();
    return (
      <Button
        onClick={() => {
          show({ title: "Saved", text: "3 documents", tone: "success" });
        }}
      >
        Save
      </Button>
    );
  }

  it("announces a toast and removes it when dismissed", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Save" }));
    const toast = await screen.findByRole("status");
    expect(toast).toHaveTextContent("Saved");
    expect(toast.closest("[aria-live]")).toHaveAttribute("aria-live", "polite");
    await user.click(screen.getByRole("button", { name: "Dismiss notification" }));
    await vi.waitFor(() => {
      expect(screen.queryByText("Saved")).not.toBeInTheDocument();
    });
  });

  it("auto-dismisses after the reading time", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime.bind(vi) });
      render(
        <ToastProvider>
          <Trigger />
        </ToastProvider>,
      );
      await user.click(screen.getByRole("button", { name: "Save" }));
      expect(await screen.findByText("Saved")).toBeInTheDocument();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(6000);
      });
      expect(screen.queryByText("Saved")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("Theme", () => {
  function Switch() {
    const { resolved, setMode } = useTheme();
    return (
      <Button
        onClick={() => {
          setMode(resolved === "dark" ? "light" : "dark");
        }}
      >
        {resolved}
      </Button>
    );
  }

  it("persists the chosen theme and restores it on the next mount", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem(THEME_KEY, "light");
    const first = render(
      <ThemeProvider>
        <Switch />
      </ThemeProvider>,
    );
    expect(document.documentElement.dataset.theme).toBe("light");
    await user.click(screen.getByRole("button", { name: "light" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem(THEME_KEY)).toBe("dark");
    first.unmount();
    document.documentElement.dataset.theme = "light";
    render(
      <ThemeProvider>
        <Switch />
      </ThemeProvider>,
    );
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(screen.getByRole("button", { name: "dark" })).toBeInTheDocument();
  });
});

describe("CommandPalette", () => {
  const targets: Target[] = [
    { label: "Shipments", to: "/shipments", group: "Workspace", icon: null },
    { label: "Documents", to: "/documents", group: "Workspace", icon: null },
    { label: "Settings", to: "/settings", group: "System", icon: null },
  ];
  function Harness() {
    const [open, setOpen] = useState(false);
    return <CommandPalette targets={targets} open={open} onOpenChange={setOpen} />;
  }

  it("opens with ⌘K, filters, navigates with Enter and closes with Escape", async () => {
    const user = userEvent.setup();
    const router = createMemoryRouter(
      [
        { path: "/", element: <Harness /> },
        { path: "/settings", element: <p>settings page</p> },
      ],
      { initialEntries: ["/"] },
    );
    render(<RouterProvider router={router} />);
    await user.keyboard("{Meta>}k{/Meta}");
    const input = await screen.findByRole("combobox", { name: "Go to" });
    expect(input).toHaveFocus();
    await user.keyboard("{Escape}");
    await vi.waitFor(() => {
      expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    });
    await user.keyboard("{Control>}k{/Control}");
    await user.type(await screen.findByRole("combobox"), "set");
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Settings"]);
    await user.keyboard("{Enter}");
    expect(await screen.findByText("settings page")).toBeInTheDocument();
  });

  it("shows an empty result and keeps the arrow selection in range", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Harness />
      </MemoryRouter>,
    );
    await user.keyboard("{Meta>}k{/Meta}");
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}");
    expect(screen.getAllByRole("option").at(-1)).toHaveAttribute("aria-selected", "true");
    await user.type(screen.getByRole("combobox"), "zzz");
    expect(screen.getByText("No matching page")).toBeInTheDocument();
  });
});
