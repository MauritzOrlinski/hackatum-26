import { Link } from "react-router";

import { IntervalBar } from "~/components/charts/IntervalBar";
import { Card, CardHeader } from "~/components/ui/Card";
import { Eyebrow } from "~/components/ui/Sheet";
import type { Estimate, SiteEstimate } from "~/lib/api";
import { formatAdaptive, formatSigned } from "~/lib/format";
import { inSectorOrder, sectorLabel } from "~/lib/labels";
import { sitePath } from "~/lib/paths";

import { EvidenceBadge } from "./EvidenceBadge";

const LEVEL_LABEL: Record<Estimate["level"], string> = {
  output: "Counted in a registry",
  peers: "Its water points, against other organisations' points nearby",
  site: "Measured at its sites, against a comparison ring",
  district: "Districts where it works, against the rest of the country",
};
const LEVELS = Object.keys(LEVEL_LABEL) as Estimate["level"][];

/** One card per sector with its counts and estimates, grouped by how they were obtained. */
export function EstimateList({ estimates }: { estimates: Estimate[] }) {
  return (
    <div className="space-y-4">
      {inSectorOrder(estimates.map((e) => e.sector)).map((sector) => (
        <Card key={sector}>
          <CardHeader title={sectorLabel(sector)} />
          <div className="space-y-6 px-5 py-5">
            {LEVELS.map((level) => {
              const rows = estimates.filter(
                (e) => e.sector === sector && e.level === level,
              );
              if (!rows.length) return null;
              return (
                <div key={level}>
                  <Eyebrow>{LEVEL_LABEL[level]}</Eyebrow>
                  <div className="mt-1 divide-y divide-line/70">
                    {rows.map((e) => (
                      <EstimateRow key={e.metric} estimate={e} />
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      ))}
    </div>
  );
}

function EstimateRow({ estimate: e }: { estimate: Estimate }) {
  const isCount = e.level === "output";
  return (
    <div className="py-4">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1 basis-80">
          <div className="font-medium">{e.metric}</div>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-muted">
            {e.basis}
          </p>
        </div>
        <div className="flex flex-col items-end gap-2">
          <div className="flex items-center gap-3">
            <span className="text-xl font-semibold tracking-tight tabular-nums">
              {isCount ? formatAdaptive(e.value) : formatSigned(e.value)}
              {e.unit && (
                <span className="text-sm font-normal text-muted">
                  {" "}
                  {e.unit}
                </span>
              )}
            </span>
            <EvidenceBadge evidence={e.evidence} />
          </div>
          {!isCount && (
            <IntervalBar
              value={e.value}
              low={e.low}
              high={e.high}
              higherIsBetter={e.higher_is_better ?? true}
            />
          )}
        </div>
      </div>
      {e.sites && <SiteBreakdown sites={e.sites} />}
    </div>
  );
}

/** The sites behind an averaged estimate: a link for one, a fold-out table for several. */
function SiteBreakdown({ sites }: { sites: SiteEstimate[] }) {
  if (sites.length === 1) {
    return (
      <Link
        to={sitePath(sites[0].site_id)}
        className="mt-2 inline-block text-xs font-medium text-accent hover:underline"
      >
        See {sites[0].name} on the map
      </Link>
    );
  }
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-xs font-medium text-accent">
        Each of the {sites.length} sites
      </summary>
      <table className="mt-2 w-full max-w-3xl text-xs">
        <thead>
          <tr className="text-left text-subtle">
            <th className="border-b border-line py-1.5 font-medium">Site</th>
            <th className="border-b border-line py-1.5 font-medium">Start</th>
            <th className="border-b border-line py-1.5 text-right font-medium">
              Change
            </th>
            <th className="border-b border-line py-1.5 text-right font-medium">
              95 % interval
            </th>
            <th className="border-b border-line py-1.5 pl-4 font-medium">
              Verdict
            </th>
          </tr>
        </thead>
        <tbody>
          {sites.map((s) => (
            <tr key={s.site_id}>
              <td className="border-b border-line/70 py-1.5 pr-2">
                <Link
                  to={sitePath(s.site_id)}
                  className="text-accent hover:underline"
                >
                  {s.name}
                </Link>
              </td>
              <td className="border-b border-line/70 py-1.5 tabular-nums">
                {s.start_year}
              </td>
              <td className="border-b border-line/70 py-1.5 text-right tabular-nums">
                {formatSigned(s.value)}
              </td>
              <td className="border-b border-line/70 py-1.5 text-right tabular-nums text-muted">
                {s.low !== null && s.high !== null
                  ? `${formatSigned(s.low)} to ${formatSigned(s.high)}`
                  : "too few years"}
              </td>
              <td className="border-b border-line/70 py-1.5 pl-4">
                <EvidenceBadge evidence={s.evidence} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
