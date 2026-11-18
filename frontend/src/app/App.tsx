import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, ViewTransition } from "react";
import { createBrowserRouter, Navigate, Outlet, RouterProvider } from "react-router";
import type { RouteObject } from "react-router";
import { ToastProvider } from "../components/Toast/Toast";
import { ThemeProvider } from "../theme/theme";
import { NAV } from "./nav";
import { Placeholder } from "./Placeholder";

const queryClient = new QueryClient();

// Dev-only gallery: `import.meta.env.DEV` is statically false in production builds, so the
// gallery and its demo data are removed from the bundle entirely.
const Gallery = import.meta.env.DEV ? lazy(() => import("../design/Gallery")) : null;

/**
 * Route continuity: router navigations run as React transitions, so React's <ViewTransition>
 * animates them with the View Transitions API (crossfade by default; named shared elements
 * morph). Without the API, or with reduced motion (global.css), the change is instant.
 */
function RootLayout() {
  return (
    <ViewTransition>
      <Outlet />
    </ViewTransition>
  );
}

const pages: RouteObject[] = [
  { path: "/", element: <Navigate to="/shipments" replace /> },
  ...NAV.flatMap((s) => s.items)
    .filter((i) => !i.devOnly)
    .map((i) => ({ path: i.to, element: <Placeholder /> })),
  ...(Gallery
    ? [
        {
          path: "/design",
          element: (
            <Suspense fallback={null}>
              <Gallery />
            </Suspense>
          ),
        },
      ]
    : []),
  { path: "*", element: <Placeholder /> },
];

const routes: RouteObject[] = [{ element: <RootLayout />, children: pages }];

export function App({
  router = createBrowserRouter(routes),
}: {
  router?: ReturnType<typeof createBrowserRouter>;
}) {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <RouterProvider router={router} />
        </ToastProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}

export { routes };
