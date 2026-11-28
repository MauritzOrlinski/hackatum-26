import { useState } from "react";
import { useSearchParams } from "react-router";

import { Page } from "~/components/layout/AppHeader";
import { OrganisationTable } from "~/components/organisation/OrganisationTable";
import { Card } from "~/components/ui/Card";
import { SearchInput, Select, Switch } from "~/components/ui/Field";
import { Notice, Skeleton } from "~/components/ui/Notice";
import { fetchOrganisations } from "~/lib/api";
import { plural } from "~/lib/format";
import {
  COUNTRY_LABEL,
  ORG_TYPE_LABEL,
  SECTOR_LABEL,
  SECTOR_ORDER,
} from "~/lib/labels";
import { APP_NAME } from "~/lib/theme";
import { useAsync, useDebounced } from "~/lib/useAsync";

export function meta() {
  return [{ title: `Organisations · ${APP_NAME}` }];
}

const PAGE_SIZE = 50;
const ALL_TYPES = "all";
const DEFAULT_TYPE = "ngo";

interface Filters {
  q: string;
  type: string;
  sector: string;
  country: string;
  measured: boolean;
}

function filtersFrom(params: URLSearchParams): Filters {
  return {
    q: params.get("q") ?? "",
    type: params.get("type") ?? DEFAULT_TYPE,
    sector: params.get("sector") ?? "",
    country: params.get("country") ?? "",
    measured: params.get("measured") === "1",
  };
}

/** Only what differs from the defaults goes into the address. */
function paramsFrom(f: Filters): Record<string, string> {
  return {
    ...(f.q && { q: f.q }),
    ...(f.type !== DEFAULT_TYPE && { type: f.type }),
    ...(f.sector && { sector: f.sector }),
    ...(f.country && { country: f.country }),
    ...(f.measured && { measured: "1" }),
  };
}

/** Searchable directory of every organisation with an activity in the loaded countries. */
export default function OrganisationsPage() {
  // Filters are kept in state and mirrored to the address, so the back button
  // returns to the same list. (Reading them from the address alone lags behind typing.)
  const [params, setParams] = useSearchParams();
  const [filters, setFilters] = useState(() => filtersFrom(params));
  const [limit, setLimit] = useState(PAGE_SIZE);

  const change = (patch: Partial<Filters>) => {
    const next = { ...filters, ...patch };
    setFilters(next);
    setLimit(PAGE_SIZE);
    setParams(paramsFrom(next), { replace: true });
  };

  const query = useDebounced(filters, 200); // wait for a pause in typing
  const result = useAsync(
    () =>
      fetchOrganisations({
        q: query.q,
        sector: query.sector,
        country: query.country,
        org_type: query.type === ALL_TYPES ? "" : query.type,
        measured: query.measured,
        limit,
      }),
    [query, limit],
    { keepPrevious: true },
  );

  return (
    <Page>
      <h1 className="text-2xl font-semibold tracking-tight">Organisations</h1>
      <p className="mt-2 max-w-3xl text-sm text-muted">
        Everyone named on an aid activity, a water point, a forest carbon
        project or a mini-grid. Names are as reported: the same organisation can
        appear more than once, and the type is what the reporter entered.
      </p>

      <Card className="mt-6">
        <div className="flex flex-wrap items-center gap-2.5 border-b border-line px-5 py-4">
          <div className="w-full sm:w-72">
            <SearchInput
              value={filters.q}
              onChange={(q) => change({ q })}
              placeholder="Search by name"
            />
          </div>
          <Select
            label="Type"
            value={filters.type}
            onChange={(type) => change({ type })}
          >
            <option value={ALL_TYPES}>All types</option>
            {Object.entries(ORG_TYPE_LABEL).map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </Select>
          <Select
            label="Sector"
            value={filters.sector}
            onChange={(sector) => change({ sector })}
          >
            <option value="">All sectors</option>
            {SECTOR_ORDER.map((s) => (
              <option key={s} value={s}>
                {SECTOR_LABEL[s]}
              </option>
            ))}
          </Select>
          <Select
            label="Country"
            value={filters.country}
            onChange={(country) => change({ country })}
          >
            <option value="">All countries</option>
            {Object.entries(COUNTRY_LABEL).map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </Select>
          <div className="sm:ml-auto">
            <Switch
              checked={filters.measured}
              onChange={(measured) => change({ measured })}
              hint="Organisations with a forest project or mini-grid that has a comparison ring"
            >
              With measured sites
            </Switch>
          </div>
        </div>

        {result.status === "loading" && (
          <div className="p-5">
            <Skeleton lines={8} />
          </div>
        )}
        {result.status === "error" && (
          <div className="p-5">
            <Notice>{result.message}</Notice>
          </div>
        )}
        {result.status === "ready" && (
          <>
            <p className="px-5 pt-4 text-xs text-subtle">
              {plural(result.data.total, "organisation")}, largest first
            </p>
            {result.data.total === 0 ? (
              <div className="p-5">
                <Notice>
                  Nothing matches. Try "All types": many organisations have no
                  type in the source data.
                </Notice>
              </div>
            ) : (
              <OrganisationTable rows={result.data.organisations} />
            )}
            {result.data.organisations.length < result.data.total && (
              <div className="px-5 py-4">
                <button
                  type="button"
                  onClick={() => setLimit(limit + PAGE_SIZE)}
                  className="rounded-lg border border-line px-3 py-1.5 text-sm font-medium shadow-card transition-colors hover:bg-canvas"
                >
                  Show more
                </button>
              </div>
            )}
          </>
        )}
      </Card>
    </Page>
  );
}
