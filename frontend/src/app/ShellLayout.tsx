import { ViewTransition } from "react";
import { Outlet } from "react-router";
import { AppShell } from "../components/AppShell/AppShell";

/**
 * The persistent shell for every working route. Only the content inside the scroller
 * changes on navigation, inside React's <ViewTransition> with the "route" class: it
 * crossfades and settles upward (global.css). The sidebar stays still and its pill glides.
 */
export function ShellLayout() {
  return (
    <AppShell>
      <ViewTransition default="route">
        <Outlet />
      </ViewTransition>
    </AppShell>
  );
}
