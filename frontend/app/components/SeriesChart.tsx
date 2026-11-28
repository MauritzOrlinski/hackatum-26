import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { Timeseries } from "~/lib/api";

const SITE_COLOR = "#257de0";
const CONTROL_COLOR = "#f47230";

interface Point {
  t: number; // middle of the period, ms
  label: string;
  site: number | null;
  control: number | null;
}

const ts = (isoDate: string) => Date.parse(`${isoDate}T00:00:00Z`);

/** Join the site and control series on period_start. */
function toPoints(
  data: Timeseries,
  periodLabel: (start: string, end: string) => string,
): Point[] {
  const byStart = new Map<string, Point>();
  for (const kind of ["site", "control"] as const) {
    for (const v of data[kind]?.values ?? []) {
      let p = byStart.get(v.period_start);
      if (!p) {
        p = {
          t: (ts(v.period_start) + ts(v.period_end)) / 2,
          label: periodLabel(v.period_start, v.period_end),
          site: null,
          control: null,
        };
        byStart.set(v.period_start, p);
      }
      p[kind] = v.value;
    }
  }
  return [...byStart.values()].sort((a, b) => a.t - b.t);
}

interface Props {
  data: Timeseries;
  unit: string;
  decimals: number;
  showDots: boolean;
  periodLabel: (start: string, end: string) => string;
  emptyHint: string;
  /** Legend names; the defaults describe a point site. */
  siteLabel?: string;
  controlLabel?: string;
  /** Word on the vertical marker: a well is installed, a project starts. */
  startWord?: string;
}

/** Site vs. control over time, with a vertical marker at the install date. */
export function SeriesChart({
  data,
  unit,
  decimals,
  showDots,
  periodLabel,
  emptyHint,
  siteLabel = "Site (1 km)",
  controlLabel = "Control (2–5 km ring)",
  startWord = "Installed",
}: Props) {
  const points = toPoints(data, periodLabel);
  if (!points.some((p) => p.site !== null || p.control !== null)) {
    return (
      <p className="rounded bg-gray-50 p-3 text-sm text-gray-600">
        {emptyHint}
      </p>
    );
  }

  const end = Math.max(Date.now(), points[points.length - 1].t);
  // The axis starts with the series (some reach back to 2012) but never after 2019,
  // so charts of one point stay comparable.
  const startYear = Math.min(2019, new Date(points[0].t).getUTCFullYear());
  const axisStart = Date.UTC(startYear, 0, 1);
  const step = new Date(end).getUTCFullYear() - startYear > 10 ? 2 : 1;
  const yearTicks: number[] = [];
  for (let y = startYear; Date.UTC(y, 0, 1) <= end; y += step)
    yearTicks.push(Date.UTC(y, 0, 1));
  const install = data.install_date ? ts(data.install_date) : null;
  const installLabel =
    data.install_date && data.install_date_precision === "year"
      ? `${startWord} ${data.install_date.slice(0, 4)}`
      : startWord;
  const fmt = (v: number) => v.toFixed(decimals);

  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart
        data={points}
        margin={{ top: 18, right: 12, bottom: 0, left: 0 }}
      >
        <CartesianGrid stroke="#e7e7e7" vertical={false} />
        <XAxis
          dataKey="t"
          type="number"
          scale="time"
          domain={[axisStart, end]}
          ticks={yearTicks}
          tickFormatter={(t: number) => String(new Date(t).getUTCFullYear())}
          tick={{ fontSize: 11, fill: "#6b6b6b" }}
          stroke="#c9c9c9"
        />
        <YAxis
          width={44}
          domain={["auto", "auto"]}
          tickFormatter={fmt}
          tick={{ fontSize: 11, fill: "#6b6b6b" }}
          stroke="#c9c9c9"
        />
        <Tooltip
          labelFormatter={(_, payload) => payload?.[0]?.payload?.label ?? ""}
          formatter={(value, name) => [
            `${fmt(Number(value))}${unit ? ` ${unit}` : ""}`,
            name,
          ]}
          contentStyle={{ fontSize: 12 }}
        />
        <Legend
          iconType="plainline"
          itemSorter={null}
          wrapperStyle={{ fontSize: 12 }}
          formatter={(name) => <span style={{ color: "#1a1a1a" }}>{name}</span>}
        />
        {install !== null && (
          <ReferenceLine
            x={install}
            stroke="#1a1a1a"
            strokeDasharray="4 3"
            label={{
              value: installLabel,
              position: "top",
              fontSize: 11,
              fill: "#1a1a1a",
            }}
          />
        )}
        <Line
          name={siteLabel}
          dataKey="site"
          stroke={SITE_COLOR}
          strokeWidth={2}
          dot={
            showDots
              ? { r: 4, fill: SITE_COLOR, stroke: "#fff", strokeWidth: 2 }
              : false
          }
          isAnimationActive={false}
        />
        <Line
          name={controlLabel}
          dataKey="control"
          stroke={CONTROL_COLOR}
          strokeWidth={2}
          dot={
            showDots
              ? { r: 4, fill: CONTROL_COLOR, stroke: "#fff", strokeWidth: 2 }
              : false
          }
          isAnimationActive={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
