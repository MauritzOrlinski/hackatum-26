import { INDICATOR_OPTIONS, type HeatIndicator } from "./indicatorOptions";
import { useEffect, useRef, useState } from "react";

import { Switch } from "~/components/ui/Field";
import { CloseIcon, FilterIcon, SearchIcon } from "~/components/ui/icons";
import {
  type MapSector,
  type OrganisationRow,
  fetchOrganisations,
} from "~/lib/api";
import { plural } from "~/lib/format";
import { orgTypeLabel } from "~/lib/labels";
import { useAsync, useDebounced } from "~/lib/useAsync";

/** What each sector adds to the two heat maps. */
const SECTOR_OPTIONS: { id: MapSector; label: string; text: string }[] = [
  {
    id: "water",
    label: "Water",
    text: "Water points and water projects · change in share of points with water",
  },
  {
    id: "forest",
    label: "Forest",
    text: "Forest projects · change in forest loss",
  },
  {
    id: "energy",
    label: "Energy",
    text: "Mini-grids and energy projects · change in night lights",
  },
  {
    id: "other",
    label: "Other sectors",
    text: "Health, education, food security and more · activity only, no measured improvement",
  },
];
const MIN_QUERY = 2;
const MAX_RESULTS = 8;

/** An organisation picked in the search. */
export interface PickedOrg {
  id: string;
  name: string;
}

interface Props {
  indicators: HeatIndicator[];
  onIndicators: (indicators: HeatIndicator[]) => void;
  sectors: MapSector[];
  onSectors: (sectors: MapSector[]) => void;
  orgs: PickedOrg[];
  onOrgs: (orgs: PickedOrg[]) => void;
}

/** The bar floating over the top left of the map: organisation search and the sector filter. */
export function MapToolbar({ sectors, onSectors, orgs, onOrgs, indicators, onIndicators }: Props) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<"results" | "filter" | null>(null);
  const root = useRef<HTMLDivElement>(null);

  // close the dropdown on a click elsewhere or on Escape
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(null);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(null);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  const pick = (org: OrganisationRow) => {
    if (!orgs.some((o) => o.id === org.id))
      onOrgs([...orgs, { id: org.id, name: org.name }]);
    setQuery("");
    setOpen(null);
  };
  const toggleSector = (id: MapSector, on: boolean) =>
    onSectors(
      SECTOR_OPTIONS.map((o) => o.id).filter((s) =>
        s === id ? on : sectors.includes(s),
      ),
    );
  const total = SECTOR_OPTIONS.length + INDICATOR_OPTIONS.length;
  const selected = sectors.length + indicators.length;
  const filtered = selected < total;

  return (
    <div
      ref={root}
      className="theme-dark absolute left-3 top-3 z-20 w-[min(400px,calc(100%-1.5rem))]"
    >
      <div className="flex h-12 items-center gap-1 rounded-full border border-line bg-surface/95 pl-4 pr-1.5 shadow-float backdrop-blur focus-within:border-accent">
        <span className="text-subtle">
          <SearchIcon />
        </span>
        <input
          type="search"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen("results");
          }}
          onFocus={() => setOpen("results")}
          placeholder="Search organisations"
          aria-label="Search organisations to show only them"
          className="focus-on-parent h-full min-w-0 flex-1 bg-transparent px-2 text-sm text-ink outline-none placeholder:text-subtle"
        />
        <button
          type="button"
          onClick={() => setOpen(open === "filter" ? null : "filter")}
          aria-expanded={open === "filter"}
          className={`flex h-9 items-center gap-1.5 rounded-full px-3 text-xs font-medium transition-colors ${
            open === "filter" || filtered
              ? "bg-ink text-surface"
              : "text-muted hover:bg-canvas hover:text-ink"
          }`}
        >
          <FilterIcon />
          {filtered
            ? `${selected} of ${total}`
            : "Filter"}
        </button>
      </div>

      {open === "results" && query.trim().length >= MIN_QUERY && (
        <Dropdown>
          <SearchResults query={query.trim()} picked={orgs} onPick={pick} />
        </Dropdown>
      )}

      {open === "filter" && (
        <Dropdown>
          <div className="max-h-[calc(100dvh-9rem)] space-y-3 overflow-y-auto p-4">
            <p className="text-xs font-medium text-ink">
              Sectors included in the heat maps
            </p>
            {SECTOR_OPTIONS.map((option) => (
              <Switch
                key={option.id}
                checked={sectors.includes(option.id)}
                onChange={(on) => toggleSector(option.id, on)}
              >
                <span className="block text-xs font-medium">
                  {option.label}
                </span>
                <span className="block text-xs text-muted">{option.text}</span>
              </Switch>
            ))}
            <p className="border-t border-line pt-3 text-xs font-medium text-ink">
              Outcome indicators
            </p>
            <p className="text-xs text-muted">
              Each indicator applies to the modes listed below. National indicators
              adjust districts with a selected local measurement.
            </p>
            {INDICATOR_OPTIONS.map((option) => (
              <Switch
                key={option.id}
                checked={indicators.includes(option.id)}
                onChange={(on) => onIndicators(
                  INDICATOR_OPTIONS.map((item) => item.id).filter((id) =>
                    id === option.id ? on : indicators.includes(id),
                  ),
                )}
              >
                <span className="block text-xs font-medium">{option.label}</span>
                <span className="block text-xs text-muted">{option.text}</span>
              </Switch>
            ))}
          </div>
        </Dropdown>
      )}

      {orgs.length > 0 && (
        <div className="mt-2 rounded-2xl border border-line bg-surface/95 p-3 text-xs shadow-float backdrop-blur">
          <ul className="flex flex-wrap gap-1.5">
            {orgs.map((org) => (
              <li
                key={org.id}
                className="flex max-w-full items-center gap-1 rounded-full bg-canvas py-1 pl-3 pr-1 font-medium"
              >
                <span className="truncate">{org.name}</span>
                <button
                  type="button"
                  onClick={() => onOrgs(orgs.filter((o) => o.id !== org.id))}
                  aria-label={`Remove ${org.name}`}
                  className="rounded-full p-1 text-muted hover:bg-line hover:text-ink"
                >
                  <CloseIcon />
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-muted">
            Activity and water points show only{" "}
            {orgs.length === 1 ? "this organisation" : "these organisations"}.
            The improvement is measured per district and stays as it is.
          </p>
        </div>
      )}
    </div>
  );
}

function Dropdown({ children }: { children: React.ReactNode }) {
  return (
    <div className="absolute inset-x-0 top-14 z-10 overflow-hidden rounded-2xl border border-line bg-surface shadow-float">
      {children}
    </div>
  );
}

function SearchResults({
  query,
  picked,
  onPick,
}: {
  query: string;
  picked: PickedOrg[];
  onPick: (org: OrganisationRow) => void;
}) {
  const debounced = useDebounced(query, 200);
  const result = useAsync(
    () => fetchOrganisations({ q: debounced, limit: MAX_RESULTS }),
    [debounced],
    { keepPrevious: true },
  );
  if (result.status === "loading")
    return <p className="p-4 text-xs text-muted">Searching…</p>;
  if (result.status === "error")
    return <p className="p-4 text-xs text-muted">{result.message}</p>;
  const { organisations, total } = result.data;
  if (organisations.length === 0)
    return (
      <p className="p-4 text-xs text-muted">
        No organisation matches “{query}”.
      </p>
    );
  return (
    <>
      <ul className="max-h-80 overflow-y-auto py-1.5">
        {organisations.map((org) => {
          const isPicked = picked.some((p) => p.id === org.id);
          return (
            <li key={org.id}>
              <button
                type="button"
                disabled={isPicked}
                onClick={() => onPick(org)}
                className="block w-full px-4 py-2 text-left transition-colors hover:bg-canvas disabled:opacity-50"
              >
                <span className="block truncate text-sm font-medium text-ink">
                  {org.name}
                </span>
                <span className="block truncate text-xs text-muted">
                  {[
                    org.org_type && orgTypeLabel(org.org_type),
                    plural(org.activities, "activity", "activities"),
                    org.water_points > 0 &&
                      plural(org.water_points, "water point"),
                    plural(org.countries.length, "country", "countries"),
                    isPicked && "shown",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {total > organisations.length && (
        <p className="border-t border-line px-4 py-2 text-xs text-subtle">
          {plural(total - organisations.length, "more match", "more matches")}.
          Type more to narrow it down.
        </p>
      )}
    </>
  );
}
