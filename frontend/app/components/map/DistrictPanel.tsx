import { Link } from "react-router";

import { Notice, Skeleton } from "~/components/ui/Notice";
import { Eyebrow, Sheet } from "~/components/ui/Sheet";
import { fetchRegionAt, type RegionSummary } from "~/lib/api";
import { formatNumber, formatPercent, plural } from "~/lib/format";
import {
  countryLabel,
  inSectorOrder,
  orgTypeLabel,
  sectorLabel,
} from "~/lib/labels";
import { ngoPath } from "~/lib/paths";
import { useAsync } from "~/lib/useAsync";

/** District indicators shown as a small table. */
const INDICATORS = [
  { id: "population", label: "Population", unit: "", decimals: 0 },
  { id: "forest_loss_ha", label: "Forest loss", unit: "ha", decimals: 0 },
  { id: "ntl_mean", label: "Night lights", unit: "nW/cm²/sr", decimals: 2 },
  { id: "ndvi_mean", label: "Greenness (NDVI)", unit: "", decimals: 2 },
  { id: "rain_mm", label: "Rainfall", unit: "mm", decimals: 0 },
];
const YEARS = [2015, 2020, 2025];
const WEALTH_YEAR = 2021;
const MAX_ORGS = 6;

type Organisation = RegionSummary["organisations"][number];

interface Props {
  lon: number;
  lat: number;
  onClose: () => void;
}

/** What is known about the district under a map click: indicators and who works there. */
export function DistrictPanel({ lon, lat, onClose }: Props) {
  const state = useAsync(() => fetchRegionAt(lon, lat), [lon, lat]);
  const data = state.status === "ready" ? state.data : null;

  return (
    <Sheet
      title={data?.region.name ?? "District"}
      subtitle={data ? `District · ${countryLabel(data.region.country)}` : null}
      onClose={onClose}
    >
      {state.status === "loading" && <Skeleton lines={6} />}
      {state.status === "error" && (
        <Notice>
          No district data here. Click inside a country that has been loaded.
        </Notice>
      )}
      {data && (
        <div className="space-y-7">
          <IndicatorTable indicators={data.indicators} />
          {data.literacy && <LiteracyCard data={data.literacy} />}
          {data.under_five_mortality && (
            <NationalCard data={data.under_five_mortality} mortality />
          )}
          {data.clean_cooking && <NationalCard data={data.clean_cooking} />}
          {data.basic_sanitation && (
            <NationalCard data={data.basic_sanitation} sanitation />
          )}
          <section>
            <Eyebrow>Organisations with located activities</Eyebrow>
            <p className="mb-4 mt-1.5 text-xs text-muted">
              The share is how a district-wide result would be divided between
              them: by reported budget where every one reports a budget,
              otherwise equally. It is not evidence of who caused what.
            </p>
            {data.organisations.length === 0 ? (
              <Notice>
                No activity with coordinates in this district. Most reported aid
                activities name only the country.
              </Notice>
            ) : (
              <div className="space-y-5">
                {inSectorOrder(data.organisations.map((o) => o.sector)).map(
                  (sector) => (
                    <SectorOrganisations
                      key={sector}
                      sector={sector}
                      organisations={data.organisations.filter(
                        (o) => o.sector === sector,
                      )}
                    />
                  ),
                )}
              </div>
            )}
          </section>
        </div>
      )}
    </Sheet>
  );
}

function IndicatorTable({
  indicators,
}: {
  indicators: RegionSummary["indicators"];
}) {
  const valueIn = (id: string, year: number) =>
    indicators[id]?.find((p) => p.year === year)?.value ?? null;
  const wealth = valueIn("rwi", WEALTH_YEAR);

  return (
    <section>
      <Eyebrow>District indicators</Eyebrow>
      <table className="mt-2 w-full text-sm">
        <thead>
          <tr className="text-xs text-subtle">
            <th className="border-b border-line py-1.5 text-left font-medium">
              Per year
            </th>
            {YEARS.map((y) => (
              <th
                key={y}
                className="border-b border-line py-1.5 text-right font-medium"
              >
                {y}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {INDICATORS.map((ind) => (
            <tr key={ind.id}>
              <td className="border-b border-line/70 py-2">
                {ind.label}
                {ind.unit && (
                  <span className="text-xs text-subtle"> {ind.unit}</span>
                )}
              </td>
              {YEARS.map((y) => {
                const v = valueIn(ind.id, y);
                return (
                  <td
                    key={y}
                    className="border-b border-line/70 py-2 text-right tabular-nums"
                  >
                    {v === null ? "–" : formatNumber(v, ind.decimals)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-subtle">
        Population ends in 2020.
        {wealth !== null &&
          ` Relative wealth index ${wealth.toFixed(2)} (0 is the country average; a single snapshot from Meta, not comparable between countries).`}
      </p>
    </section>
  );
}

function SectorOrganisations({
  sector,
  organisations,
}: {
  sector: string;
  organisations: Organisation[];
}) {
  const byBudget = organisations[0].share_method === "budget";
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="text-sm font-semibold">{sectorLabel(sector)}</h4>
        <span className="text-xs text-subtle">
          {plural(organisations.length, "organisation")} · shared{" "}
          {byBudget ? "by budget" : "equally"}
        </span>
      </div>
      <ul className="mt-1.5">
        {organisations.slice(0, MAX_ORGS).map((o) => (
          <li
            key={o.organisation_id}
            className="flex items-baseline gap-3 border-b border-line/70 py-2 text-sm"
          >
            <span className="min-w-0 flex-1">
              <Link
                to={ngoPath(o.organisation_id)}
                className="font-medium text-accent hover:underline"
              >
                {o.name ?? o.organisation_id}
              </Link>
              <span className="text-xs text-subtle">
                {o.org_type ? ` · ${orgTypeLabel(o.org_type)}` : ""} ·{" "}
                {plural(o.activities, "activity", "activities")}
              </span>
            </span>
            <span className="w-10 text-right tabular-nums">
              {formatPercent(o.share)}
            </span>
          </li>
        ))}
      </ul>
      {organisations.length > MAX_ORGS && (
        <p className="mt-1.5 text-xs text-subtle">
          and {organisations.length - MAX_ORGS} more
        </p>
      )}
    </div>
  );
}

function LiteracyCard({
  data,
}: {
  data: NonNullable<RegionSummary["literacy"]>;
}) {
  const first = data.series[0];
  return (
    <section>
      <Eyebrow>National adult literacy · ages 15+</Eyebrow>
      <p className="mt-2 text-xl font-semibold tabular-nums">
        {data.latest
          ? `${data.latest.value.toFixed(1)}% · ${data.latest.year}`
          : "No observation available"}
      </p>
      <p className="mt-2 text-xs text-muted">
        {data.eligible
          ? "Counts in the wellbeing and improvement scores with a quarter of the weight of a local measurement."
          : data.status === "stale"
            ? `Latest observation is over ${data.max_age} years old: left out of the scores and grey on the literacy map.`
            : "Literacy is unavailable, so it is left out of the scores."}{" "}
        This country-level figure is shared by every district. It does not
        measure local literacy or NGO impact.
      </p>
      {data.change_pp !== null && data.latest && (
        <p className="mt-2 text-sm tabular-nums">
          {data.change_pp >= 0 ? "+" : ""}
          {data.change_pp.toFixed(1)} percentage points, {first.year}–
          {data.latest.year}. The improvement score compares 2016–20 with
          2021–25.
        </p>
      )}
      {data.series.length > 0 && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer text-accent">
            Observation history ({data.series.length} years)
          </summary>
          <p className="mt-2 text-muted">
            Reported observations only; gaps are not interpolated.
          </p>
          <div className="mt-2 max-h-48 overflow-auto">
            <table className="w-full tabular-nums">
              <thead>
                <tr>
                  <th className="text-left">Year</th>
                  <th className="text-right">Literate adults</th>
                </tr>
              </thead>
              <tbody>
                {data.series.map((p) => (
                  <tr key={p.year} className="border-b border-line">
                    <td className="py-1">{p.year}</td>
                    <td className="text-right">{p.value.toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      <p className="mt-3 text-xs text-subtle">
        <a
          href={data.source}
          target="_blank"
          rel="noreferrer"
          className="text-accent hover:underline"
        >
          World Bank / UNESCO UIS
        </a>{" "}
        · snapshot updated {data.updated}
      </p>
    </section>
  );
}

function NationalCard({
  data,
  mortality = false,
  sanitation = false,
}: {
  data: NonNullable<RegionSummary["clean_cooking"]>;
  mortality?: boolean;
  sanitation?: boolean;
}) {
  const unit = mortality ? " per 1,000 live births" : "%";
  const title = mortality
    ? "National under-five mortality"
    : sanitation
      ? "National basic sanitation"
      : "National clean cooking access";
  return (
    <section>
      <Eyebrow>{title}</Eyebrow>
      <p className="mt-2 text-xl font-semibold tabular-nums">
        {data.latest
          ? `${data.latest.value.toFixed(1)}${unit} · ${data.latest.year}`
          : "No estimate available"}
      </p>
      <p className="mt-2 text-xs text-muted">
        {mortality
          ? "Deaths before age five; lower is better."
          : sanitation
            ? "Population using improved sanitation facilities not shared with other households; higher is better."
            : "Population with access to clean cooking fuels and technologies; higher is better."}{" "}
        {data.eligible
          ? "Counts in the wellbeing and improvement scores with a quarter of the weight of a local measurement."
          : data.status === "stale"
            ? `Over ${data.max_age} years old: left out of the scores and grey on its map.`
            : "Unavailable, so it is left out of the scores."}{" "}
        National estimates shared by every district, not local measurements or
        evidence of NGO impact.
      </p>
      {data.change !== null && data.latest && (
        <p className="mt-2 text-sm tabular-nums">
          {data.change >= 0 ? "+" : ""}
          {data.change.toFixed(1)}{" "}
          {mortality ? "deaths per 1,000 live births" : "percentage points"},{" "}
          {data.series[0].year}–{data.latest.year}. The improvement score
          compares 2016–20 with 2021–25.
        </p>
      )}
      {data.series.length > 0 && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer text-accent">
            Estimate history ({data.series.length} years)
          </summary>
          <p className="mt-2 text-muted">
            Published estimates; annual values are not independent annual
            surveys. Gaps are not interpolated by this app.
          </p>
          <div className="mt-2 max-h-48 overflow-auto">
            <table className="w-full tabular-nums">
              <thead>
                <tr>
                  <th className="text-left">Year</th>
                  <th className="text-right">
                    {mortality ? "Deaths / 1,000" : "Access (%)"}
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.series.map((p) => (
                  <tr key={p.year} className="border-b border-line">
                    <td className="py-1">{p.year}</td>
                    <td className="text-right">{p.value.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      <p className="mt-3 text-xs text-subtle">
        <a
          href={data.source}
          target="_blank"
          rel="noreferrer"
          className="text-accent hover:underline"
        >
          {mortality
            ? "World Bank / UN IGME"
            : sanitation
              ? "World Bank / WHO–UNICEF JMP"
              : "World Bank / Tracking SDG 7"}
        </a>{" "}
        · snapshot updated {data.updated}
      </p>
    </section>
  );
}
