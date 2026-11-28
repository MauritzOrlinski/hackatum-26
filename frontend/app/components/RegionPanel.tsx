import { useEffect, useState } from "react";

import { fetchRegionAt, type RegionSummary } from "~/lib/api";

const SECTOR_LABEL: Record<string, string> = {
  water: "Water",
  forest: "Forest and conservation",
  energy: "Energy",
  malaria: "Malaria",
  other: "Other sectors",
};
const SECTOR_ORDER = ["water", "forest", "energy", "malaria", "other"];

/** District indicators shown as a small table: label, unit, decimals, and which years to show. */
const INDICATORS: {
  id: string;
  label: string;
  unit: string;
  decimals: number;
  modelled?: boolean;
}[] = [
  { id: "population", label: "Population", unit: "", decimals: 0 },
  { id: "forest_loss_ha", label: "Forest loss", unit: "ha", decimals: 0 },
  { id: "ntl_mean", label: "Night lights", unit: "nW/cm²/sr", decimals: 2 },
  { id: "ndvi_mean", label: "Greenness (NDVI)", unit: "", decimals: 2 },
  { id: "rain_mm", label: "Rainfall", unit: "mm", decimals: 0 },
  {
    id: "pfpr",
    label: "Malaria parasite rate",
    unit: "",
    decimals: 3,
    modelled: true,
  },
  {
    id: "itn_use",
    label: "Net use among people with a net",
    unit: "",
    decimals: 2,
    modelled: true,
  },
];
const YEARS = [2015, 2020, 2025];
const MAX_ORGS = 6;

interface Props {
  lon: number;
  lat: number;
  onClose: () => void;
}

type State =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: RegionSummary };

/** What is known about the district under a map click: indicators and who works there. */
export function RegionPanel({ lon, lat, onClose }: Props) {
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ status: "loading" });
    fetchRegionAt(lon, lat)
      .then((data) => !cancelled && setState({ status: "ready", data }))
      .catch(
        (e: Error) =>
          !cancelled && setState({ status: "error", message: e.message }),
      );
    return () => {
      cancelled = true;
    };
  }, [lon, lat]);

  const data = state.status === "ready" ? state.data : null;
  const valueIn = (id: string, year: number) =>
    data?.indicators[id]?.find((p) => p.year === year)?.value ?? null;

  return (
    <aside className="absolute inset-y-0 right-0 z-10 flex w-full max-w-md flex-col overflow-y-auto border-l border-gray-200 bg-white shadow-xl">
      <header className="flex items-start justify-between gap-4 border-b border-gray-200 p-4">
        <div>
          <h1 className="text-lg font-semibold">
            {data ? data.region.name : "District"}
          </h1>
          <p className="text-sm text-gray-600">
            {data ? `District · ${data.region.country}` : ""}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close panel"
          className="rounded px-2 py-1 text-xl leading-none text-gray-600 hover:bg-gray-100"
        >
          ×
        </button>
      </header>

      {state.status === "loading" && (
        <p className="p-4 text-sm text-gray-600">Loading…</p>
      )}
      {state.status === "error" && (
        <p className="p-4 text-sm text-gray-600">
          No district data here. Districts are loaded for Uganda, Kenya,
          Tanzania, Rwanda and Ethiopia.
        </p>
      )}
      {data && (
        <div className="space-y-6 p-4 text-sm">
          <section>
            <h2 className="mb-1 font-medium">District indicators</h2>
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-gray-200 text-left text-gray-500">
                  <th className="py-1 font-medium">Per year</th>
                  {YEARS.map((y) => (
                    <th key={y} className="py-1 text-right font-medium">
                      {y}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {INDICATORS.map((ind) => (
                  <tr key={ind.id} className="border-b border-gray-100">
                    <td className="py-1">
                      {ind.label}
                      {ind.unit ? (
                        <span className="text-gray-500"> ({ind.unit})</span>
                      ) : null}
                      {ind.modelled ? (
                        <span className="text-gray-500"> *</span>
                      ) : null}
                    </td>
                    {YEARS.map((y) => {
                      const v = valueIn(ind.id, y);
                      return (
                        <td key={y} className="py-1 text-right tabular-nums">
                          {v === null
                            ? "–"
                            : v.toLocaleString("en", {
                                minimumFractionDigits: ind.decimals,
                                maximumFractionDigits: ind.decimals,
                              })}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-1 text-xs text-gray-500">
              * Modelled estimates (Malaria Atlas Project) that use net coverage
              as an input. Population ends in 2020.
            </p>
            {valueIn("rwi", 2021) !== null && (
              <p className="mt-2 text-xs text-gray-600">
                Relative wealth index: <strong>{valueIn("rwi", 2021)!.toFixed(2)}</strong> (0 is the
                country average; a single snapshot from Meta, not comparable between countries).
              </p>
            )}
          </section>

          <section>
            <h2 className="font-medium">
              Organisations with located activities here
            </h2>
            <p className="mb-2 text-xs text-gray-600">
              The share is how a district-wide result would be divided between
              them: by reported budget where every one reports a budget,
              otherwise equally. It is not evidence of who caused what.
            </p>
            {data.organisations.length === 0 && (
              <p className="rounded bg-gray-50 p-3 text-xs text-gray-600">
                No activity with coordinates in this district. Most reported aid
                activities name only the country.
              </p>
            )}
            {SECTOR_ORDER.filter((s) =>
              data.organisations.some((o) => o.sector === s),
            ).map((sector) => {
              const orgs = data.organisations.filter(
                (o) => o.sector === sector,
              );
              return (
                <div key={sector} className="mb-3">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                    {SECTOR_LABEL[sector] ?? sector} · {orgs.length}{" "}
                    organisation
                    {orgs.length === 1 ? "" : "s"} ·{" "}
                    {orgs[0].share_method === "budget"
                      ? "shared by budget"
                      : "shared equally"}
                  </h3>
                  <table className="w-full text-xs">
                    <tbody>
                      {orgs.slice(0, MAX_ORGS).map((o) => (
                        <tr
                          key={o.organisation_id}
                          className="border-b border-gray-100"
                        >
                          <td className="py-1 pr-2">
                            {o.name ?? o.organisation_id}
                            {o.org_type ? (
                              <span className="text-gray-500">
                                {" "}
                                · {o.org_type}
                              </span>
                            ) : null}
                          </td>
                          <td className="whitespace-nowrap py-1 text-right tabular-nums text-gray-600">
                            {o.activities} activit
                            {o.activities === 1 ? "y" : "ies"}
                          </td>
                          <td className="w-12 py-1 text-right tabular-nums">
                            {(o.share * 100).toFixed(0)}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {orgs.length > MAX_ORGS && (
                    <p className="mt-1 text-xs text-gray-500">
                      and {orgs.length - MAX_ORGS} more
                    </p>
                  )}
                </div>
              );
            })}
          </section>
        </div>
      )}
    </aside>
  );
}
