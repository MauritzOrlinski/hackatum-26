import { Link } from "react-router";

import { SeriesChart } from "~/components/charts/SeriesChart";
import { Notice, Skeleton } from "~/components/ui/Notice";
import { Eyebrow, Sheet } from "~/components/ui/Sheet";
import {
  fetchSiteAccess,
  fetchTimeseries,
  fetchWaterPoint,
  type Sector,
  type WaterPointDetail,
} from "~/lib/api";
import { MARKET_PATH } from "~/lib/paths";
import { useAsync } from "~/lib/useAsync";

import { AccessCard } from "./AccessCard";
import { GROUPS, PERIOD_LABEL, chartsFor } from "./siteCharts";
import { WATER_STATUS } from "./waterPointLayer";

/** How a sector's sites are described in the chart legends and the start marker. */
const WORDING: Record<
  Sector,
  { site?: string; control?: string; start: string; started: string }
> = {
  water: { start: "Installed", started: "installed" },
  energy: { start: "Started", started: "started" },
  forest: {
    site: "Project area",
    control: "Ring 1–5 km outside",
    start: "Started",
    started: "started",
  },
};

interface Props {
  pointId: string;
  sector: Sector;
  onClose: () => void;
}

/** Indicator charts of one analysed site, each against its comparison ring. */
export function SitePanel({ pointId, sector, onClose }: Props) {
  const charts = chartsFor(sector);
  const words = WORDING[sector];
  const state = useAsync(
    async () => ({
      series: await Promise.all(
        charts.map((c) => fetchTimeseries(pointId, c.indicator)),
      ),
      // computed for a few sites so far
      access:
        (await fetchSiteAccess(pointId).catch(() => null))?.health ?? null,
      // only water sites have a WPDx record
      waterPoint:
        sector === "water"
          ? await fetchWaterPoint(pointId).catch(() => null)
          : null,
    }),
    [pointId, sector],
  );

  const info = state.status === "ready" ? state.data.series[0] : null;
  const start = info?.install_date
    ? `${words.started} ${
        info.install_date_precision === "year"
          ? info.install_date.slice(0, 4)
          : info.install_date
      }`
    : null;

  return (
    <Sheet
      title={info?.name ?? pointId}
      subtitle={[pointId, start].filter(Boolean).join(" · ")}
      onClose={onClose}
    >
      {state.status === "loading" && <Skeleton lines={6} />}
      {state.status === "error" && <Notice>{state.message}</Notice>}
      {state.status === "ready" && (
        <div className="space-y-7">
          {state.data.waterPoint && (
            <WaterPointSummary wp={state.data.waterPoint} />
          )}
          {state.data.access && <AccessCard access={state.data.access} />}
          {GROUPS.filter((g) => charts.some((c) => c.group === g)).map(
            (group) => (
              <section key={group} className="space-y-5">
                <Eyebrow>{group}</Eyebrow>
                {charts.map((chart, i) =>
                  chart.group !== group ? null : (
                    <div key={chart.indicator}>
                      <h4 className="text-sm font-semibold">{chart.title}</h4>
                      <p className="mb-2 mt-0.5 text-xs text-muted">
                        {chart.note}
                      </p>
                      <SeriesChart
                        data={state.data.series[i]}
                        unit={chart.unit}
                        decimals={chart.decimals}
                        showDots={chart.period !== "month"}
                        periodLabel={PERIOD_LABEL[chart.period]}
                        siteLabel={words.site}
                        controlLabel={words.control}
                        startWord={words.start}
                        emptyHint={`No values yet. Run: uv run pipeline compute --indicator ${chart.indicator} --aoi all`}
                      />
                    </div>
                  ),
                )}
              </section>
            ),
          )}
          <p className="border-t border-line pt-4 text-xs text-subtle">
            These are the raw series. Before-and-after estimates for forest and
            electrification sites are on the page of the organisation behind
            them, in the{" "}
            <Link to={MARKET_PATH} className="text-accent hover:underline">
              Market
            </Link>
            .
          </p>
        </div>
      )}
    </Sheet>
  );
}

/** What WPDx says about the point: the ground truth the charts are compared with. */
function WaterPointSummary({ wp }: { wp: WaterPointDetail }) {
  const status = WATER_STATUS.find((s) => s.id === wp.status_id);
  return (
    <div className="rounded-xl bg-canvas p-3.5 text-sm">
      <div className="flex items-center gap-2 font-medium">
        <span
          className="h-2.5 w-2.5 rounded-full"
          style={{ backgroundColor: status?.color ?? "#8a8a8a" }}
        />
        {status?.label ?? "Status unknown"}
        {wp.status_clean ? ` · ${wp.status_clean}` : ""}
      </div>
      <p className="mt-1 text-xs text-muted">
        Visited {wp.report_date ?? "–"}, reported by {wp.source ?? "–"}
        {wp.installer ? `, installed by ${wp.installer}` : ""}.{" "}
        {wp.water_tech_clean ?? wp.water_source_clean ?? ""}
      </p>
    </div>
  );
}
