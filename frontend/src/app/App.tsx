import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";
import type { RouteObject } from "react-router";
import { queryRetry } from "../api/client";
import { ToastProvider } from "../components/Toast/Toast";
import { ThemeProvider } from "../theme/theme";
import { NAV } from "./nav";
import { Home } from "./home/Home";
import { Placeholder } from "./Placeholder";
import { ShellLayout } from "./ShellLayout";
import { Inspection } from "./inspection/Inspection";
import { ShipmentDetail } from "./shipments/ShipmentDetail";
import { ShipmentsList } from "./shipments/ShipmentsList";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: queryRetry,
      refetchOnWindowFocus: true,
    },
  },
});

// Dev-only gallery: `import.meta.env.DEV` is statically false in production builds, so the
// gallery and its demo data are removed from the bundle entirely.
const Gallery = import.meta.env.DEV ? lazy(() => import("../design/Gallery")) : null;

const shellRoutes: RouteObject[] = [
  { index: true, element: <Home /> },
  { path: "shipments", element: <ShipmentsList /> },
  { path: "shipments/:id", element: <ShipmentDetail /> },
  { path: "shipments/:sid/documents/:did", element: <Inspection /> },
  ...NAV.flatMap((s) => s.items)
    .filter((i) => !i.devOnly && i.to !== "/" && i.to !== "/shipments")
    .map((i) => ({ path: i.to, element: <Placeholder /> })),
  { path: "*", element: <Placeholder /> },
];

const routes: RouteObject[] = [
  { path: "/", element: <ShellLayout />, children: shellRoutes },
  // The dev-only gallery has its own layout and is not part of the app shell.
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
];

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
