import { Check, Download, Plus, Search, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { Button } from "../../components/Button/Button";
import type { ButtonVariant } from "../../components/Button/Button";
import { Checkbox } from "../../components/Checkbox/Checkbox";
import { IconButton } from "../../components/IconButton/IconButton";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { Select } from "../../components/Select/Select";
import { STATUS_META, StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { TextField } from "../../components/TextField/TextField";
import { Toggle } from "../../components/Toggle/Toggle";
import { VALUE_KIND_META, ValueKindTag } from "../../components/ValueKindTag/ValueKindTag";
import type { ValueKind } from "../../components/ValueKindTag/ValueKindTag";
import { STATUSES } from "../../tokens/tokens";
import { Group, Section, State } from "../parts";

const VARIANTS: ButtonVariant[] = ["primary", "contrast", "secondary", "ghost", "danger"];
const ICONS = {
  primary: <Upload />,
  contrast: <Check />,
  secondary: <Download />,
  ghost: <Plus />,
  danger: <Trash2 />,
};
const NAMES = {
  primary: "Upload",
  contrast: "Approve",
  secondary: "Export CSV",
  ghost: "Add note",
  danger: "Delete",
};
const VIEWS = [
  { id: "fields", label: "Fields" },
  { id: "evidence", label: "Evidence" },
  { id: "audit", label: "Audit" },
];

export function Buttons() {
  return (
    <Section
      id="buttons"
      title="Buttons"
      lede="Pill buttons. Primary uses the calm blue accent; contrast (black, white in dark) is for neutral high-emphasis actions; quiet secondary and ghost; danger for destructive actions. Hover changes tone only; press scales to 0.975; loading keeps the button's width."
    >
      {VARIANTS.map((v) => (
        <Group key={v} title={`Button — ${v}`}>
          <State label="default">
            <Button variant={v} icon={ICONS[v]}>
              {NAMES[v]}
            </Button>
          </State>
          <State label="hover">
            <Button variant={v} icon={ICONS[v]} data-demo="hover">
              {NAMES[v]}
            </Button>
          </State>
          <State label="focus">
            <Button variant={v} icon={ICONS[v]} data-demo="focus">
              {NAMES[v]}
            </Button>
          </State>
          <State label="active (pressed)">
            <Button variant={v} icon={ICONS[v]} data-demo="active">
              {NAMES[v]}
            </Button>
          </State>
          <State label="disabled">
            <Button variant={v} icon={ICONS[v]} disabled>
              {NAMES[v]}
            </Button>
          </State>
          <State label="loading">
            <Button variant={v} icon={ICONS[v]} loading>
              {NAMES[v]}
            </Button>
          </State>
          <State label="small">
            <Button variant={v} size="sm">
              {NAMES[v]}
            </Button>
          </State>
          <State label="large">
            <Button variant={v} size="lg" icon={ICONS[v]}>
              {NAMES[v]}
            </Button>
          </State>
          <State label="empty" />
          <State label="error" />
          <State label="selected" />
        </Group>
      ))}
      <Group title="IconButton (accessible name required)">
        <State label="default">
          <IconButton label="Search" icon={<Search />} />
        </State>
        <State label="hover">
          <IconButton label="Search" icon={<Search />} data-demo="hover" />
        </State>
        <State label="focus">
          <IconButton label="Search" icon={<Search />} data-demo="focus" />
        </State>
        <State label="active">
          <IconButton label="Search" icon={<Search />} data-demo="active" />
        </State>
        <State label="selected (pressed)">
          <IconButton label="Search" icon={<Search />} aria-pressed />
        </State>
        <State label="disabled">
          <IconButton label="Search" icon={<Search />} disabled />
        </State>
        <State label="loading">
          <IconButton label="Searching" icon={<Search />} loading />
        </State>
        <State label="empty" />
        <State label="error" />
      </Group>
    </Section>
  );
}

export function Inputs() {
  const [on, setOn] = useState(true);
  const [check, setCheck] = useState(true);
  const [view, setView] = useState("fields");
  const opts = [
    { value: "ci", label: "Commercial invoice" },
    { value: "pl", label: "Packing list" },
    { value: "bl", label: "Bill of lading" },
  ];
  return (
    <Section
      id="inputs"
      title="Inputs"
      lede="Pill fields with a reserved hint line, so validation never shifts the layout. Control borders meet 3:1; errors show an icon and text."
    >
      <Group title="TextField" wide>
        <State label="default (empty, placeholder)">
          <TextField label="Reviewer" placeholder="Your name" />
        </State>
        <State label="filled">
          <TextField
            label="Reviewer"
            defaultValue="A. Reviewer"
            hint="Recorded in the audit trail"
          />
        </State>
        <State label="hover">
          <TextField label="Reviewer" defaultValue="A. Reviewer" data-demo="hover" />
        </State>
        <State label="focus">
          <TextField label="Reviewer" defaultValue="A. Reviewer" data-demo="focus" />
        </State>
        <State label="with icon">
          <TextField
            label="Search shipments"
            hideLabel
            icon={<Search />}
            placeholder="Search shipments"
          />
        </State>
        <State label="loading">
          <TextField label="Container number" defaultValue="MSCU1234565" loading />
        </State>
        <State label="disabled">
          <TextField label="Reviewer" defaultValue="A. Reviewer" disabled />
        </State>
        <State label="error">
          <TextField
            label="Container number"
            defaultValue="MSCU1234566"
            error="Check digit should be 5"
          />
        </State>
      </Group>
      <Group title="Select" wide>
        <State label="default">
          <Select label="Document type" options={opts} />
        </State>
        <State label="hover">
          <Select label="Document type" options={opts} data-demo="hover" />
        </State>
        <State label="focus">
          <Select label="Document type" options={opts} data-demo="focus" />
        </State>
        <State label="disabled">
          <Select label="Document type" options={opts} disabled />
        </State>
        <State label="error">
          <Select label="Document type" options={opts} error="Choose a document type" />
        </State>
      </Group>
      <Group title="Checkbox">
        <State label="unchecked">
          <Checkbox label="Dense rows" />
        </State>
        <State label="checked (selected)">
          <Checkbox
            label="Dense rows"
            checked={check}
            onChange={() => {
              setCheck(!check);
            }}
          />
        </State>
        <State label="indeterminate">
          <Checkbox label="All rows" indeterminate readOnly />
        </State>
        <State label="hover">
          <Checkbox label="Dense rows" data-demo="hover" />
        </State>
        <State label="focus">
          <Checkbox label="Dense rows" data-demo="focus" />
        </State>
        <State label="disabled">
          <Checkbox label="Dense rows" disabled />
        </State>
        <State label="disabled checked">
          <Checkbox label="Dense rows" disabled checked readOnly />
        </State>
        <State label="error">
          <Checkbox label="Evidence reviewed" invalid />
        </State>
      </Group>
      <Group title="SegmentedControl (radiogroup; thumb slides on a spring)" wide>
        <State label="default (selected)">
          <SegmentedControl label="Panel view" items={VIEWS} value={view} onChange={setView} />
        </State>
        <State label="hover">
          <SegmentedControl
            label="Panel view"
            items={VIEWS}
            value="fields"
            onChange={() => undefined}
            demo="hover"
          />
        </State>
        <State label="focus">
          <SegmentedControl
            label="Panel view"
            items={VIEWS}
            value="evidence"
            onChange={() => undefined}
            demo="focus"
          />
        </State>
        <State label="small">
          <SegmentedControl
            label="Density"
            size="sm"
            items={[
              { id: "compact", label: "Compact" },
              { id: "regular", label: "Regular" },
            ]}
            value="compact"
            onChange={() => undefined}
          />
        </State>
        <State label="segment disabled">
          <SegmentedControl
            label="Panel view"
            items={[...VIEWS.slice(0, 2), { id: "audit", label: "Audit", disabled: true }]}
            value="fields"
            onChange={() => undefined}
          />
        </State>
        <State label="disabled">
          <SegmentedControl
            label="Panel view"
            items={VIEWS}
            value="fields"
            onChange={() => undefined}
            disabled
          />
        </State>
      </Group>
      <Group title="Toggle">
        <State label="on (selected)">
          <Toggle label="Live mode" checked={on} onChange={setOn} />
        </State>
        <State label="off">
          <Toggle label="Live mode" checked={false} onChange={() => undefined} />
        </State>
        <State label="hover">
          <Toggle label="Live mode" checked onChange={() => undefined} data-demo="hover" />
        </State>
        <State label="focus">
          <Toggle label="Live mode" checked={false} onChange={() => undefined} data-demo="focus" />
        </State>
        <State label="disabled">
          <Toggle label="Live mode" checked={false} disabled onChange={() => undefined} />
        </State>
        <State label="disabled on">
          <Toggle label="Live mode" checked disabled onChange={() => undefined} />
        </State>
      </Group>
    </Section>
  );
}

export function StatusSection() {
  return (
    <Section
      id="status"
      title="Status and value kinds"
      lede="Status is always a badge with an icon (or dot) and text, never colour alone. The four value kinds differ by icon, label and border shape, so they stay distinguishable in greyscale."
    >
      <Group title="StatusBadge (icon)">
        {STATUSES.map((s) => (
          <State key={s} label={s}>
            <StatusBadge status={s} />
          </State>
        ))}
      </Group>
      <Group title="StatusBadge (dot)">
        {STATUSES.map((s) => (
          <State key={s} label={STATUS_META[s].label}>
            <StatusBadge status={s} dot />
          </State>
        ))}
      </Group>
      <Group title="ValueKindTag">
        {(Object.keys(VALUE_KIND_META) as ValueKind[]).map((k) => (
          <State key={k} label={`${VALUE_KIND_META[k].label} — ${VALUE_KIND_META[k].shape}`}>
            <ValueKindTag kind={k} />
          </State>
        ))}
      </Group>
    </Section>
  );
}
