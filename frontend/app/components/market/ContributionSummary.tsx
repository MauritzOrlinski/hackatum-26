import { useState } from "react";
import { Link } from "react-router";

import { EvidenceBadge } from "~/components/organisation/EvidenceBadge";
import type { Contribution, Engagement } from "~/lib/api";
import { formatNumber, formatPercent, formatUsd, plural } from "~/lib/format";
import { countryLabel } from "~/lib/labels";
import { sitePath } from "~/lib/paths";

const SHOWN = 6;

const RESULT_COLOR: Record<NonNullable<Engagement["result"]>, string> = {
  improved: "text-good",
  "no effect": "text-muted",
  worsened: "text-warn",
};

/**
 * Whether the districts an NGO worked in improved more than districts without any NGO, how
 * much it invested, and its share of each district among the organisations there.
 */
export function ContributionSummary({
  contribution,
}: {
  /** Null without a located activity. */
  contribution: Contribution | null;
}) {
  const [all, setAll] = useState(false);
  if (!contribution) {
    return <p className="p-5 text-sm text-muted">No located activities.</p>;
  }
  const c = contribution;
  const listed = all ? c.engagements : c.engagements.slice(0, SHOWN);
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <div>
          <div className="text-2xl font-semibold tabular-nums tracking-tight">
            {c.measured ? `${c.improved} of ${c.measured}` : "–"}
          </div>
          <div className="text-xs text-subtle">
            districts improved
            {c.measured > 0 &&
              ` · ${formatPercent(c.improved / c.measured)}, chance ${formatPercent(c.base_rate)}`}
          </div>
        </div>
        <EvidenceBadge evidence={c.verdict} />
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 border-t border-line px-5 py-4 text-sm sm:grid-cols-4">
        <Figure label="No effect" value={formatNumber(c.no_effect)} />
        <Figure label="Worsened" value={formatNumber(c.worsened)} />
        <Figure
          label="Invested"
          value={c.budget_usd === null ? "–" : formatUsd(c.budget_usd)}
        />
        <Figure
          label="Owned improvements"
          value={formatNumber(c.owned_improved, 1)}
        />
      </dl>
      <ul className="divide-y divide-line border-t border-line text-sm">
        {listed.map((e) => (
          <li
            key={e.district + e.country}
            className="flex items-center gap-3 px-5 py-2.5"
          >
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">
                {e.district}, {countryLabel(e.country)}
              </div>
              <div className="text-xs text-subtle">
                {[
                  e.start_year,
                  plural(e.activities, "activity", "activities"),
                  e.budget_usd !== null && formatUsd(e.budget_usd),
                  `${formatPercent(e.share)} share`,
                  `${formatNumber(e.other_orgs)} others`,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </div>
            </div>
            <span
              className={`shrink-0 text-xs font-medium ${e.result ? RESULT_COLOR[e.result] : "text-subtle"}`}
            >
              {e.result ?? "not measured"}
            </span>
          </li>
        ))}
      </ul>
      {c.sites > 0 && <Sites contribution={c} />}
      {c.districts > SHOWN && (
        <div className="flex items-center justify-between border-t border-line px-5 py-3 text-xs text-subtle">
          <span>
            {listed.length} of {plural(c.districts, "district")}
          </span>
          {!all && c.engagements.length > SHOWN && (
            <button
              type="button"
              onClick={() => setAll(true)}
              className="font-medium text-accent hover:underline"
            >
              Show more
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** The analysed sites: night lights at the place itself against the ring around it. */
function Sites({ contribution: c }: { contribution: Contribution }) {
  return (
    <div className="border-t border-line">
      <div className="px-5 pt-3 text-xs text-subtle">
        {plural(c.sites, "site")} against {c.sites === 1 ? "its" : "their"}{" "}
        surroundings · {c.sites_improved} improved, {c.sites_worsened} worsened
      </div>
      <ul className="divide-y divide-line text-sm">
        {c.site_results.map((s) => (
          <li key={s.point_id} className="flex items-center gap-3 px-5 py-2.5">
            <Link
              to={sitePath(s.point_id)}
              className="min-w-0 flex-1 truncate font-medium hover:text-accent"
            >
              {s.name ?? "Site"}
            </Link>
            <span className="shrink-0 text-xs text-subtle">{s.start_year}</span>
            <span
              className={`shrink-0 text-xs font-medium ${RESULT_COLOR[s.result]}`}
            >
              {s.result}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-subtle">{label}</dt>
      <dd className="font-semibold tabular-nums">{value}</dd>
    </div>
  );
}
