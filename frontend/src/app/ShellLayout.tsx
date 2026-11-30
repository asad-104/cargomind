import { ViewTransition } from "react";
import { Outlet } from "react-router";
import { useReviewQueue } from "../api/queries";
import { AppShell } from "../components/AppShell/AppShell";
import { RecordedBadge } from "../recorded/RecordedBadge";
import { RECORDED } from "../recorded/mode";

/**
 * The persistent shell for every working route. Only the content inside the scroller
 * changes on navigation, inside React's <ViewTransition> with the "route" class: it
 * crossfades and settles upward (global.css). The sidebar stays still and its pill glides.
 */
export function ShellLayout() {
  // The sidebar shows how many items need a person (a real count, refreshed live).
  const queue = useReviewQueue({ limit: 1 });
  return (
    <AppShell
      counts={{ "/review": queue.data?.counts_total }}
      toolbarBadge={RECORDED ? <RecordedBadge /> : undefined}
      footer={RECORDED ? "Recorded demo · read-only" : undefined}
    >
      <ViewTransition default="route">
        <Outlet />
      </ViewTransition>
    </AppShell>
  );
}
