import { NavLink } from "react-router";

import { LegalLinks } from "~/components/legal/LegalLinks";
import { useAccount } from "~/lib/account";
import { ACCOUNT_PATH, MAP_PATH, MARKET_PATH } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";

const NAV = [
  { to: MAP_PATH, label: "Map", end: true },
  { to: MARKET_PATH, label: "Market", end: false },
];

/** Bar at the top of every page: product name, the two sections, and the account. */
export function AppHeader() {
  const { account } = useAccount();
  // dark on every page, so the bar does not change when you switch between map and market
  return (
    <header className="theme-dark sticky top-0 z-20 flex h-14 items-center gap-6 border-b border-line bg-surface px-4 sm:px-6">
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
      {account !== undefined && (
        <NavLink
          to={ACCOUNT_PATH}
          className="ml-auto rounded-lg px-3 py-1.5 text-sm font-medium text-muted transition-colors hover:bg-canvas hover:text-ink"
        >
          {account ? account.account.name : "Sign in"}
        </NavLink>
      )}
    </header>
  );
}

/** Centred column for the pages that are not the map, with the legal links at its foot. */
export function Page({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-6xl px-4 sm:px-6">
      <main className="py-8">{children}</main>
      <footer className="border-t border-line py-4">
        <LegalLinks className="text-subtle" />
      </footer>
    </div>
  );
}
