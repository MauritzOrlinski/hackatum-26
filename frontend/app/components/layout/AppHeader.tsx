import { NavLink, useLocation } from "react-router";

import { MAP_PATH, ORGANISATIONS_PATH } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";

const NAV = [
  { to: MAP_PATH, label: "Map", end: true },
  { to: ORGANISATIONS_PATH, label: "Organisations", end: false },
];

/** Bar at the top of every page: product name and the two sections. */
export function AppHeader() {
  // the map page is dark, the header follows it
  const onMap = useLocation().pathname === MAP_PATH;
  return (
    <header
      className={`${onMap ? "theme-dark " : ""}sticky top-0 z-20 flex h-14 items-center gap-6 border-b border-line bg-surface/85 px-4 backdrop-blur sm:px-6`}
    >
      <NavLink
        to={MAP_PATH}
        className="text-[15px] font-semibold tracking-tight"
      >
        {APP_NAME}
      </NavLink>
      <nav className="flex items-center gap-1" aria-label="Sections">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              `rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                isActive
                  ? "bg-canvas text-ink"
                  : "text-muted hover:bg-canvas hover:text-ink"
              }`
            }
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
      <p className="ml-auto hidden text-xs text-subtle md:block">
        Open data on who works where, and what changed there
      </p>
    </header>
  );
}

/** Centred column for the pages that are not the map. */
export function Page({ children }: { children: React.ReactNode }) {
  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">{children}</main>
  );
}
