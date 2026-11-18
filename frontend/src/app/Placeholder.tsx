import { House } from "lucide-react";
import { useLocation, useNavigate } from "react-router";
import { Button } from "../components/Button/Button";
import { EmptyState } from "../components/EmptyState/EmptyState";
import { NAV } from "./nav";
import { Page } from "./Page";

/** A route whose screen is not in this version: say so plainly, with a way back. */
export function Placeholder() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const item = NAV.flatMap((s) => s.items).find((i) => i.to === pathname);
  const title = item?.label ?? "Not found";
  return (
    <Page title={title}>
      <EmptyState
        icon={item?.icon ?? <House />}
        title={item ? "Not available in this version" : "This page does not exist"}
        text={
          item
            ? `The ${item.label.toLowerCase()} view is not part of this version of CargoMind. Home shows live counts, recent shipments and recent activity.`
            : "Check the address, or go back to Home."
        }
        action={
          <Button
            variant="secondary"
            icon={<House />}
            onClick={() => {
              void navigate("/");
            }}
          >
            Go to Home
          </Button>
        }
      />
    </Page>
  );
}
