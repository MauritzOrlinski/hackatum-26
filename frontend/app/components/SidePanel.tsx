import { useEffect, useState } from "react";

import { SeriesChart } from "~/components/SeriesChart";
import { fetchTimeseries, type Timeseries } from "~/lib/api";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monthYear = (iso: string) => `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;

interface Props {
  pointId: string;
  onClose: () => void;
}

type State =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; ndvi: Timeseries; ntl: Timeseries };

export function SidePanel({ pointId, onClose }: Props) {
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ status: "loading" });
    Promise.all([fetchTimeseries(pointId, "ndvi_dry"), fetchTimeseries(pointId, "ntl")])
      .then(([ndvi, ntl]) => !cancelled && setState({ status: "ready", ndvi, ntl }))
      .catch((e: Error) => !cancelled && setState({ status: "error", message: e.message }));
    return () => {
      cancelled = true;
    };
  }, [pointId]);

  return (
    <aside className="absolute inset-y-0 right-0 z-10 flex w-full max-w-md flex-col overflow-y-auto border-l border-gray-200 bg-white shadow-xl">
      <header className="flex items-start justify-between gap-4 border-b border-gray-200 p-4">
        <div>
          <h1 className="text-lg font-semibold">
            {state.status === "ready" ? state.ndvi.name : pointId}
          </h1>
          <p className="text-sm text-gray-600">
            {pointId}
            {state.status === "ready" && state.ndvi.install_date
              ? ` · installed ${state.ndvi.install_date}`
              : ""}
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

      {state.status === "loading" && <p className="p-4 text-sm text-gray-600">Loading…</p>}
      {state.status === "error" && <p className="p-4 text-sm text-red-700">{state.message}</p>}
      {state.status === "ready" && (
        <div className="space-y-6 p-4">
          <section>
            <h2 className="font-medium">Dry-season vegetation (NDVI)</h2>
            <p className="mb-2 text-xs text-gray-600">
              Median NDVI per dry season, Sentinel-2, 10 m. Higher means greener.
            </p>
            <SeriesChart
              data={state.ndvi}
              unit=""
              decimals={2}
              showDots
              periodLabel={(s, e) => `Dry season ${monthYear(s)} – ${monthYear(e)}`}
              emptyHint="No NDVI values yet. Run: uv run pipeline compute --indicator ndvi_dry --aoi all"
            />
          </section>
          <section>
            <h2 className="font-medium">Night lights</h2>
            <p className="mb-2 text-xs text-gray-600">
              Mean radiance per month (nW/cm²/sr), VIIRS, about 500 m.
            </p>
            <SeriesChart
              data={state.ntl}
              unit="nW/cm²/sr"
              decimals={2}
              showDots={false}
              periodLabel={(s) => monthYear(s)}
              emptyHint="No night-light values yet. Run: uv run pipeline compute --indicator ntl --aoi all"
            />
          </section>
          <p className="text-xs text-gray-500">
            Raw indicator series only. No before/after statistics are computed in this phase.
          </p>
        </div>
      )}
    </aside>
  );
}
