import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";

import {
  fetchOrganisations,
  organisationPath,
  type OrganisationRow,
} from "~/lib/api";
import {
  COUNTRY_LABEL,
  ORG_TYPE_LABEL,
  SECTOR_LABEL,
  SECTOR_ORDER,
} from "~/lib/labels";

export function meta() {
  return [{ title: "Organisations" }];
}

const PAGE = 50;
const select =
  "rounded border border-gray-300 bg-white px-2 py-1.5 text-sm text-gray-900";

/** Searchable directory of every organisation with an activity in the five countries. */
export default function Organisations() {
  // Filters are kept in state and mirrored to the URL, so the back button
  // returns to the same list. (Reading them from the URL alone lags behind typing.)
  const [params, setParams] = useSearchParams();
  const [filters, setFilters] = useState({
    q: params.get("q") ?? "",
    sector: params.get("sector") ?? "",
    country: params.get("country") ?? "",
    type: params.get("type") ?? "ngo",
    measured: params.get("measured") ?? "",
  });
  const { q, sector, country } = filters;
  const orgType = filters.type;
  const measured = filters.measured === "1";
  const [limit, setLimit] = useState(PAGE);
  const [result, setResult] = useState<{
    total: number;
    organisations: OrganisationRow[];
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const set = (key: keyof typeof filters, value: string) => {
    const next = { ...filters, [key]: value };
    setFilters(next);
    setLimit(PAGE);
    setParams(
      Object.entries(next).filter(
        ([k, v]) => v && !(k === "type" && v === "ngo"),
      ),
      { replace: true },
    );
  };

  useEffect(() => {
    let cancelled = false;
    // wait for a pause in typing before asking the server
    const timer = setTimeout(() => {
      fetchOrganisations({
        q,
        sector,
        country,
        org_type: orgType === "all" ? "" : orgType,
        measured,
        limit,
      })
        .then((r) => !cancelled && (setResult(r), setError(null)))
        .catch((e: Error) => !cancelled && setError(e.message));
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [q, sector, country, orgType, measured, limit]);

  return (
    <main className="mx-auto max-w-5xl px-4 py-6">
      <Link to="/" className="text-sm text-site hover:underline">
        ← Map
      </Link>
      <h1 className="mt-2 text-2xl font-semibold">Organisations</h1>
      <p className="mt-1 max-w-3xl text-sm text-gray-600">
        Everyone named on an aid activity, a water point, a forest carbon
        project, a net distribution or a mini-grid in Uganda, Kenya, Tanzania,
        Rwanda and Ethiopia. Names are as reported: the same organisation can
        appear more than once, and the type is what the reporter entered.
      </p>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <input
          type="search"
          value={q}
          onChange={(e) => set("q", e.target.value)}
          placeholder="Search by name"
          aria-label="Search by name"
          className="w-64 rounded border border-gray-300 px-3 py-1.5 text-sm"
        />
        <select
          className={select}
          aria-label="Type"
          value={orgType}
          onChange={(e) => set("type", e.target.value)}
        >
          <option value="all">All types</option>
          {Object.entries(ORG_TYPE_LABEL).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        <select
          className={select}
          aria-label="Sector"
          value={sector}
          onChange={(e) => set("sector", e.target.value)}
        >
          <option value="">All sectors</option>
          {SECTOR_ORDER.map((s) => (
            <option key={s} value={s}>
              {SECTOR_LABEL[s]}
            </option>
          ))}
        </select>
        <select
          className={select}
          aria-label="Country"
          value={country}
          onChange={(e) => set("country", e.target.value)}
        >
          <option value="">All countries</option>
          {Object.entries(COUNTRY_LABEL).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        <label
          className="flex items-center gap-2 text-sm"
          title="Organisations with a forest project or mini-grid that has a comparison ring"
        >
          <input
            type="checkbox"
            checked={measured}
            onChange={(e) => set("measured", e.target.checked ? "1" : "")}
          />
          With measured sites
        </label>
      </div>

      {error && (
        <p className="mt-4 rounded bg-gray-50 p-3 text-sm text-gray-700">
          {error}
        </p>
      )}
      {result && (
        <>
          <p className="mt-4 text-sm text-gray-600">
            {result.total.toLocaleString("en")} organisation
            {result.total === 1 ? "" : "s"}, largest first
          </p>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-300 text-left text-xs text-gray-500">
                  <th className="py-2 pr-3 font-medium">Organisation</th>
                  <th className="py-2 pr-3 font-medium">Sectors</th>
                  <th className="py-2 pr-3 font-medium">Countries</th>
                  <th className="py-2 pr-3 text-right font-medium">
                    Activities
                  </th>
                  <th className="py-2 pr-3 text-right font-medium">
                    Water points
                  </th>
                  <th className="py-2 text-right font-medium">
                    Measured sites
                  </th>
                </tr>
              </thead>
              <tbody>
                {result.organisations.map((o) => (
                  <tr key={o.id} className="border-b border-gray-100 align-top">
                    <td className="py-2 pr-3">
                      <Link
                        to={organisationPath(o.id)}
                        className="font-medium text-site hover:underline"
                      >
                        {o.name}
                      </Link>
                      {o.org_type && (
                        <span className="text-gray-500">
                          {" "}
                          · {ORG_TYPE_LABEL[o.org_type] ?? o.org_type}
                        </span>
                      )}
                    </td>
                    <td className="py-2 pr-3 text-gray-700">
                      {SECTOR_ORDER.filter((s) => o.sectors.includes(s))
                        .map((s) => SECTOR_LABEL[s])
                        .join(", ")}
                    </td>
                    <td className="py-2 pr-3 text-gray-700">
                      {o.countries.map((c) => COUNTRY_LABEL[c] ?? c).join(", ")}
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {o.activities.toLocaleString("en")}
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {o.water_points
                        ? o.water_points.toLocaleString("en")
                        : "–"}
                    </td>
                    <td className="py-2 text-right tabular-nums">
                      {o.measured_sites || "–"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {result.total === 0 && (
            <p className="mt-4 rounded bg-gray-50 p-3 text-sm text-gray-600">
              Nothing matches. Try "All types": many organisations have no type
              in the source data.
            </p>
          )}
          {result.organisations.length < result.total && (
            <button
              type="button"
              onClick={() => setLimit(limit + PAGE)}
              className="mt-4 rounded border border-gray-300 px-3 py-1.5 text-sm hover:bg-gray-50"
            >
              Show {Math.min(PAGE, result.total - result.organisations.length)}{" "}
              more
            </button>
          )}
        </>
      )}
    </main>
  );
}
