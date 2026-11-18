import { Construction, Package, Palette } from "lucide-react";
import { useLocation } from "react-router";
import { AppShell } from "../components/AppShell/AppShell";
import { EmptyState } from "../components/EmptyState/EmptyState";
import { NAV } from "./nav";

/** Phase 5a: screens are not built yet. Say so plainly instead of showing fake data. */
export function Placeholder() {
  const { pathname } = useLocation();
  const item = NAV.flatMap((s) => s.items).find((i) => i.to === pathname);
  const title = item?.label ?? "CargoMind";
  return (
    <AppShell
      crumbs={[{ label: "CargoMind", to: "/shipments" }, { label: title }]}
      panel={
        <p style={{ color: "var(--text-2)" }}>
          Evidence appears here when a field or exception is selected.
        </p>
      }
    >
      <EmptyState
        icon={<Construction />}
        title={`${title} arrives in Phase 5b`}
        text="This build contains the design system only. Screens connect to the real API in the next phase; nothing here is demo or placeholder data."
        needs={[
          {
            icon: <Package />,
            label: "Shipments",
            text: "Upload documents into a shipment",
            to: "/shipments",
          },
          ...(import.meta.env.DEV
            ? [
                {
                  icon: <Palette />,
                  label: "Design system",
                  text: "Every component and state",
                  to: "/design",
                },
              ]
            : []),
        ]}
      />
    </AppShell>
  );
}
