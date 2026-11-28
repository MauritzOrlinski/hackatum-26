import {
  isRouteErrorResponse,
  Links,
  Meta,
  Outlet,
  Scripts,
  ScrollRestoration,
} from "react-router";

import type { Route } from "./+types/root";
import "./app.css";
import { AppHeader } from "./components/layout/AppHeader";
import { APP_NAME } from "./lib/theme";

export const links: Route.LinksFunction = () => [
  { rel: "preconnect", href: "https://fonts.googleapis.com" },
  {
    rel: "preconnect",
    href: "https://fonts.gstatic.com",
    crossOrigin: "anonymous",
  },
  {
    rel: "stylesheet",
    href: "https://fonts.googleapis.com/css2?family=Inter:ital,opsz,wght@0,14..32,100..900;1,14..32,100..900&display=swap",
  },
];

export function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <meta charSet="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>{APP_NAME}</title>
        <Meta />
        <Links />
      </head>
      <body>
        {children}
        <ScrollRestoration />
        <Scripts />
      </body>
    </html>
  );
}

export function HydrateFallback() {
  return (
    <>
      <AppHeader />
      <p className="p-6 text-sm text-muted">Loading…</p>
    </>
  );
}

export default function App() {
  return (
    <>
      <AppHeader />
      <Outlet />
    </>
  );
}

export function ErrorBoundary({ error }: Route.ErrorBoundaryProps) {
  const notFound = isRouteErrorResponse(error) && error.status === 404;
  const details = notFound
    ? "The requested page could not be found."
    : error instanceof Error
      ? error.message
      : "An unexpected error occurred.";

  return (
    <>
      <AppHeader />
      <main className="mx-auto max-w-2xl px-6 py-16">
        <h1 className="text-2xl font-semibold tracking-tight">
          {notFound ? "Page not found" : "Something went wrong"}
        </h1>
        <p className="mt-2 text-sm text-muted">{details}</p>
        <button
          type="button"
          onClick={() => window.location.assign("/")}
          className="mt-6 rounded-lg bg-ink px-4 py-2 text-sm font-medium text-surface"
        >
          Back to the map
        </button>
        {import.meta.env.DEV && error instanceof Error && error.stack && (
          <pre className="mt-6 overflow-x-auto rounded-xl bg-canvas p-4 text-xs">
            <code>{error.stack}</code>
          </pre>
        )}
      </main>
    </>
  );
}
