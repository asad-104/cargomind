import { Download } from "lucide-react";
import { useState } from "react";
import { Button } from "../../components/Button/Button";
import { Card, Surface } from "../../components/Card/Card";
import { cardStyles } from "../../components/Card/Card";
import { FieldCard } from "../../components/FieldCard/FieldCard";
import { IconButton } from "../../components/IconButton/IconButton";
import { KpiCard } from "../../components/KpiCard/KpiCard";
import { LogoMark } from "../../components/Logo/Logo";
import { Thumbnail } from "../../components/Thumbnail/Thumbnail";
import examplePage from "../../app/home/example/dev-02-doc3-p1.png";
import { DemoLabel, Group, Section, State } from "../parts";

export function Cards() {
  const [value, setValue] = useState(42);
  return (
    <Section
      id="cards"
      title="Cards and surfaces"
      lede="Three surface levels and an outlined card; KPI cards without gradients; field cards for extracted values with their value kind and page citation."
    >
      <Group title="Surface and Card" wide>
        <State label="surface 1 (raised)">
          <Surface level={1} style={{ width: "100%", height: "var(--space-16)" }} />
        </State>
        <State label="surface 2 (card)">
          <Surface level={2} style={{ width: "100%", height: "var(--space-16)" }} />
        </State>
        <State label="surface 3 (pressed / inset)">
          <Surface level={3} style={{ width: "100%", height: "var(--space-16)" }} />
        </State>
        <State label="outlined">
          <Surface level="outlined" style={{ width: "100%", height: "var(--space-16)" }} />
        </State>
        <State label="card with header">
          <Card
            title="Documents"
            actions={<IconButton size="sm" label="Download all" icon={<Download />} />}
            style={{ width: "100%" }}
          >
            <span style={{ color: "var(--text-2)" }}>Three documents, one page each.</span>
          </Card>
        </State>
        <State label="selectable: hover">
          <Card
            title="Selectable card"
            className={cardStyles.selectable}
            data-demo="hover"
            style={{ width: "100%" }}
          />
        </State>
        <State label="selectable: focus">
          <Card
            title="Selectable card"
            className={cardStyles.selectable}
            data-demo="focus"
            style={{ width: "100%" }}
          />
        </State>
        <State label="selectable: selected">
          <Card
            title="Selectable card"
            className={cardStyles.selectable}
            aria-pressed="true"
            style={{ width: "100%" }}
          />
        </State>
      </Group>
      <Group title="KPI card (no gradients; numbers animate only when real data changes)" wide>
        <State label="default (demo value)">
          <div style={{ width: "100%" }}>
            <KpiCard label="Open exceptions" value={value} delta={-12.5} hint="Demo value" />
          </div>
        </State>
        <State label="tinted sky">
          <div style={{ width: "100%" }}>
            <KpiCard
              label="Fields extracted"
              value={1284}
              delta={4.2}
              tint="sky"
              hint="Demo value"
            />
          </div>
        </State>
        <State label="tinted lavender">
          <div style={{ width: "100%" }}>
            <KpiCard label="Human-confirmed" value={312} tint="lavender" hint="Demo value" />
          </div>
        </State>
        <State label="loading">
          <div style={{ width: "100%" }}>
            <KpiCard label="Open exceptions" value={null} loading />
          </div>
        </State>
        <State label="empty (no data yet)">
          <div style={{ width: "100%" }}>
            <KpiCard label="Open exceptions" value={null} hint="No shipments processed yet" />
          </div>
        </State>
        <State label="error">
          <div style={{ width: "100%" }}>
            <KpiCard label="Open exceptions" value={null} error="Could not load (HTTP 503)" />
          </div>
        </State>
        <State label="value change">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setValue((v) => v + 3);
            }}
          >
            Simulate a data change
          </Button>
        </State>
      </Group>
      <Group title="FieldCard (extracted value)" wide>
        <State label="default">
          <FieldCard label="Invoice number" value="INV-2026-0417" kind="validated" page={1} />
        </State>
        <State label="hover">
          <FieldCard
            label="Gross weight"
            value="12,480.5 kg"
            kind="ai"
            page={2}
            data-demo="hover"
          />
        </State>
        <State label="focus">
          <FieldCard
            label="Gross weight"
            value="12,480.5 kg"
            kind="ai"
            page={2}
            data-demo="focus"
          />
        </State>
        <State label="active">
          <FieldCard
            label="Gross weight"
            value="12,480.5 kg"
            kind="ai"
            page={2}
            data-demo="active"
          />
        </State>
        <State label="selected">
          <FieldCard label="Consignee" value="Demo Supply Ltd" kind="human" page={1} selected />
        </State>
        <State label="uncertain + truncated (tooltip)">
          <FieldCard
            label="Shipper"
            value="Demo Trading Company International Holdings (Asia Pacific Region) Ltd"
            kind="uncertain"
            page={1}
          />
        </State>
        <State label="empty (not on page)">
          <FieldCard label="Port of discharge" value={null} kind="ai" page={2} />
        </State>
        <State label="loading">
          <FieldCard label="Net weight" value={null} kind="ai" loading />
        </State>
        <State label="error">
          <FieldCard
            label="Net weight"
            value={null}
            kind="ai"
            error="Extraction failed on page 2"
          />
        </State>
        <State label="disabled">
          <FieldCard label="Net weight" value="12,610.0 kg" kind="ai" page={2} disabled />
        </State>
        <State label="dense">
          <FieldCard label="Container" value="MSCU 123456-5" kind="validated" page={1} dense />
        </State>
      </Group>
      <DemoLabel>KPI and field values in this section are demo data</DemoLabel>
      <Group title="Thumbnail (real page images; fixed paper frame, lazy, no layout shift)">
        <State label="loaded (synthetic dev page)">
          <Thumbnail documentId="example" src={examplePage} label="Synthetic example page" />
        </State>
        <State label="loaded, medium">
          <Thumbnail
            documentId="example"
            src={examplePage}
            size="md"
            label="Synthetic example page"
          />
        </State>
        <State label="no document yet">
          <Thumbnail documentId={null} label="No documents yet" />
        </State>
        <State label="error (cannot render)">
          <Thumbnail documentId="missing" src="data:," label="Page could not be rendered" />
        </State>
      </Group>
      <Group title="Logo (original mark; accent tile, follows the theme)">
        <State label="mark">
          <LogoMark label="CargoMind" />
        </State>
      </Group>
    </Section>
  );
}
