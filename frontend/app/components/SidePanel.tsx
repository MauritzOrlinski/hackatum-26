import { useEffect, useState } from "react";

import { SeriesChart } from "~/components/SeriesChart";
import { WATER_STATUS } from "~/components/waterPointLayer";
import {
  fetchTimeseries,
  fetchWaterPoint,
  type Indicator,
  type Sector,
  type Timeseries,
  type WaterPointDetail,
} from "~/lib/api";

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];
const monthYear = (iso: string) =>
  `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;

type Period = "season" | "year" | "month";

const PERIOD_LABEL: Record<Period, (start: string, end: string) => string> = {
  season: (s, e) => `Dry season ${monthYear(s)} – ${monthYear(e)}`,
  year: (s) => s.slice(0, 4),
  month: (s) => monthYear(s),
};

const GROUPS = ["Forest", "Vegetation", "Settlement", "Context"] as const;

interface ChartSpec {
  indicator: Indicator;
  group: (typeof GROUPS)[number];
  title: string;
  note: string;
  unit: string;
  decimals: number;
  period: Period;
  /** Sectors whose sites show this chart; charts are only fetched for these. */
  sectors: Sector[];
}

/** One chart per indicator, in display order. Each has its own y-axis. */
const CHARTS: ChartSpec[] = [
  {
    indicator: "forest_loss_pct",
    group: "Forest",
    title: "Forest loss",
    note: "Share of the area's year-2000 forest lost in each year, in % (Hansen, 30 m). Lower is better.",
    unit: "%",
    decimals: 2,
    period: "year",
    sectors: ["forest"],
  },
  {
    indicator: "dw_trees",
    group: "Forest",
    title: "Tree cover share",
    note: "Mean probability that a pixel is tree-covered, per year (Dynamic World, 10 m). Shows regrowth.",
    unit: "",
    decimals: 3,
    period: "year",
    sectors: ["forest"],
  },
  {
    indicator: "ndvi_dry",
    group: "Vegetation",
    title: "Dry-season NDVI, Sentinel-2",
    note: "Median NDVI per dry season at 10 m. Higher means greener. Slow to compute.",
    unit: "",
    decimals: 2,
    period: "season",
    sectors: ["water"],
  },
  {
    indicator: "ndvi_dry_modis",
    group: "Vegetation",
    title: "Dry-season NDVI, MODIS",
    note: "Same idea at 250 m: coarser, but cheap and with a longer history.",
    unit: "",
    decimals: 2,
    period: "season",
    sectors: ["water"],
  },
  {
    indicator: "dw_crops_dry",
    group: "Vegetation",
    title: "Cropland share in the dry season",
    note: "Mean probability that a pixel is cropland (Dynamic World, 10 m).",
    unit: "",
    decimals: 3,
    period: "season",
    sectors: ["water"],
  },
  {
    indicator: "buildings",
    group: "Settlement",
    title: "Building density",
    note: "Buildings per km² per year (Open Buildings Temporal). Data ends 2023.",
    unit: "per km²",
    decimals: 0,
    period: "year",
    sectors: ["water"],
  },
  {
    indicator: "dw_built",
    group: "Settlement",
    title: "Built-up share",
    note: "Mean probability that a pixel is built-up, per year (Dynamic World, 10 m).",
    unit: "",
    decimals: 3,
    period: "year",
    sectors: ["water"],
  },
  {
    indicator: "ntl",
    group: "Settlement",
    title: "Night lights",
    note: "Mean radiance per month (nW/cm²/sr), VIIRS, about 500 m.",
    unit: "nW/cm²/sr",
    decimals: 2,
    period: "month",
    sectors: ["water", "energy"],
  },
  {
    indicator: "rain",
    group: "Context",
    title: "Rainfall",
    note: "Total per year in mm (CHIRPS, 5.5 km). A wet year greens site and control alike.",
    unit: "mm",
    decimals: 0,
    period: "year",
    sectors: ["water"],
  },
];

interface Props {
  pointId: string;
  sector: Sector;
  onClose: () => void;
}

type State =
  | { status: "loading" }
  | { status: "error"; message: string }
  | {
      status: "ready";
      series: Timeseries[];
      waterPoint: WaterPointDetail | null;
    };

export function SidePanel({ pointId, sector, onClose }: Props) {
  const charts = CHARTS.filter((c) => c.sectors.includes(sector));
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    setState({ status: "loading" });
    Promise.all([
      Promise.all(charts.map((c) => fetchTimeseries(pointId, c.indicator))),
      // only water sites can have a WPDx record (and the hand-made test sites have none)
      sector === "water" ? fetchWaterPoint(pointId).catch(() => null) : null,
    ])
      .then(
        ([series, waterPoint]) =>
          !cancelled && setState({ status: "ready", series, waterPoint }),
      )
      .catch(
        (e: Error) =>
          !cancelled && setState({ status: "error", message: e.message }),
      );
    return () => {
      cancelled = true;
    };
  }, [pointId, sector]);

  const info = state.status === "ready" ? state.series[0] : null;

  return (
    <aside className="absolute inset-y-0 right-0 z-10 flex w-full max-w-md flex-col overflow-y-auto border-l border-gray-200 bg-white shadow-xl">
      <header className="flex items-start justify-between gap-4 border-b border-gray-200 p-4">
        <div>
          <h1 className="text-lg font-semibold">
            {info ? info.name : pointId}
          </h1>
          <p className="text-sm text-gray-600">
            {pointId}
            {info?.install_date
              ? ` · ${sector === "water" ? "installed" : "started"} ${
                  info.install_date_precision === "year"
                    ? info.install_date.slice(0, 4)
                    : info.install_date
                }`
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

      {state.status === "loading" && (
        <p className="p-4 text-sm text-gray-600">Loading…</p>
      )}
      {state.status === "error" && (
        <p className="p-4 text-sm text-red-700">{state.message}</p>
      )}
      {state.status === "ready" && (
        <div className="space-y-6 p-4">
          {state.waterPoint && <WaterPointSummary wp={state.waterPoint} />}
          {GROUPS.filter((g) => charts.some((c) => c.group === g)).map(
            (group) => (
              <div key={group} className="space-y-5">
                <h2 className="border-b border-gray-200 pb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
                  {group}
                </h2>
                {charts.map((chart, i) =>
                  chart.group !== group ? null : (
                    <section key={chart.indicator}>
                      <h3 className="font-medium">{chart.title}</h3>
                      <p className="mb-2 text-xs text-gray-600">{chart.note}</p>
                      <SeriesChart
                        data={state.series[i]}
                        unit={chart.unit}
                        decimals={chart.decimals}
                        showDots={chart.period !== "month"}
                        periodLabel={PERIOD_LABEL[chart.period]}
                        siteLabel={
                          sector === "forest" ? "Project area" : undefined
                        }
                        controlLabel={
                          sector === "forest"
                            ? "Ring 1–5 km outside"
                            : undefined
                        }
                        startWord={sector === "water" ? "Installed" : "Started"}
                        emptyHint={`No values yet. Run: uv run pipeline compute --indicator ${chart.indicator} --aoi all`}
                      />
                    </section>
                  ),
                )}
              </div>
            ),
          )}
          <p className="text-xs text-gray-500">
            Raw indicator series. The before/after estimate for forest and
            electrification sites is on the page of the organisation behind
            them, under "Organisations and their impact".
          </p>
        </div>
      )}
    </aside>
  );
}

/** What WPDx says about the point: the ground truth the charts are compared with. */
function WaterPointSummary({ wp }: { wp: WaterPointDetail }) {
  const status = WATER_STATUS.find((s) => s.id === wp.status_id);
  return (
    <section className="rounded border border-gray-200 p-3 text-sm">
      <div className="flex items-center gap-2 font-medium">
        <span
          className="inline-block h-2.5 w-2.5 rounded-full"
          style={{ backgroundColor: status?.color ?? "#8a8a8a" }}
        />
        {status?.label ?? "Status unknown"}
        {wp.status_clean ? ` · ${wp.status_clean}` : ""}
      </div>
      <p className="mt-1 text-xs text-gray-600">
        Visited {wp.report_date ?? "–"}, reported by {wp.source ?? "–"}
        {wp.installer ? `, installed by ${wp.installer}` : ""}.{" "}
        {wp.water_tech_clean ?? wp.water_source_clean ?? ""}
      </p>
    </section>
  );
}
