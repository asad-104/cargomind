import { useState } from "react";
import { Breadcrumb } from "../../components/Breadcrumb/Breadcrumb";
import { Kbd } from "../../components/Kbd/Kbd";
import { Menu } from "../../components/Menu/Menu";
import { Pagination } from "../../components/Pagination/Pagination";
import { Tabs } from "../../components/Tabs/Tabs";
import { Group, Section, State } from "../parts";

export function Navigation() {
  const [tab, setTab] = useState("fields");
  const [page, setPage] = useState(2);
  const items = [
    {
      id: "fields",
      label: "Fields",
      count: 24,
      content: <p style={{ color: "var(--text-2)" }}>Extracted fields panel.</p>,
    },
    {
      id: "exceptions",
      label: "Exceptions",
      count: 3,
      content: <p style={{ color: "var(--text-2)" }}>Exceptions panel.</p>,
    },
    {
      id: "audit",
      label: "Audit trail",
      content: <p style={{ color: "var(--text-2)" }}>Audit panel.</p>,
    },
    { id: "raw", label: "Raw text", disabled: true, content: null },
  ];
  return (
    <Section
      id="navigation"
      title="Navigation"
      lede="Breadcrumb, tabs with a gliding underline (transform only), pill pagination, the row actions menu and keyboard shortcut keys."
    >
      <Group title="Breadcrumb" wide>
        <State label="default">
          <Breadcrumb
            items={[
              { label: "Shipments", to: "/design" },
              { label: "DEMO-1043" },
              { label: "Commercial invoice" },
            ]}
          />
        </State>
        <State label="truncated current">
          <div style={{ width: "var(--size-panel)" }}>
            <Breadcrumb
              items={[
                { label: "Shipments", to: "/design" },
                { label: "Cotton apparel — Felixstowe, partial delivery with two consignees" },
              ]}
            />
          </div>
        </State>
      </Group>
      <Group title="Tabs (arrow keys, Home/End; last tab disabled)" wide>
        <State label="interactive">
          <div style={{ width: "100%" }}>
            <Tabs label="Document" items={items} value={tab} onChange={setTab} />
          </div>
        </State>
      </Group>
      <Group title="Pagination" wide>
        <State label="interactive">
          <div style={{ width: "100%" }}>
            <Pagination page={page} pages={5} total={96} onChange={setPage} />
          </div>
        </State>
      </Group>
      <Group title="Menu (row actions)">
        <State label="closed (click, Enter or ↓)">
          <Menu
            label="Row actions"
            items={[
              { label: "Open", onSelect: () => undefined },
              { label: "Reprocess", onSelect: () => undefined },
              { label: "Delete", danger: true, onSelect: () => undefined },
            ]}
          />
        </State>
        <State label="open (static)">
          <Menu
            label="Row actions preview"
            preview
            items={[
              { label: "Open", onSelect: () => undefined },
              { label: "Reprocess", onSelect: () => undefined },
              { label: "Export JSON", disabled: true, onSelect: () => undefined },
              { label: "Delete", danger: true, onSelect: () => undefined },
            ]}
          />
        </State>
      </Group>
      <Group title="Kbd">
        <State label="command palette">
          <Kbd keys={["⌘", "K"]} />
        </State>
        <State label="go to shipments">
          <Kbd keys={["G", "S"]} />
        </State>
        <State label="escape">
          <Kbd keys={["Esc"]} />
        </State>
        <State label="enter">
          <Kbd keys={["↵"]} />
        </State>
      </Group>
    </Section>
  );
}
