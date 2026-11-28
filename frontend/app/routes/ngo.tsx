import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";

import {
  fetchOrganisation,
  organisationPath,
  type Estimate,
  type Evidence,
  type OrganisationProfile,
} from "~/lib/api";
import {
  COUNTRY_LABEL,
  ORG_TYPE_LABEL,
  SECTOR_LABEL,
  SECTOR_ORDER,
} from "~/lib/labels";

export function meta() {
  return [{ title: "Organisation" }];
}

const LEVEL_LABEL: Record<Estimate["level"], string> = {
  output: "Counted in a registry",
  site: "Measured at its sites, against a comparison ring",
  district: "Districts where it works, against the rest of the country",
};
const LEVELS: Estimate["level"][] = ["output", "site", "district"];

// The verdict is always written out; colour only supports it.
const EVIDENCE_STYLE: Record<Evidence, string> = {
  reported: "border-gray-300 text-gray-600",
  "evidence found": "border-emerald-700 bg-emerald-50 text-emerald-900",
  inconclusive: "border-amber-600 bg-amber-50 text-amber-900",
  "no evidence": "border-gray-400 bg-gray-100 text-gray-800",
};

const PROJECTS_SHOWN = 20;

/** Enough digits to read the number, no more. */
function fmt(v: number): string {
  const a = Math.abs(v);
  const digits = a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3;
  return v.toLocaleString("en", {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  });
}
const signed = (v: number) =>
  (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v));

function usd(v: number): string {
  if (v >= 1e9) return `$${(v / 1e9).toFixed(1)} bn`;
  if (v >= 1e6) return `$${(v / 1e6).toFixed(1)} m`;
  if (v >= 1e3) return `$${(v / 1e3).toFixed(0)} k`;
  return `$${v.toFixed(0)}`;
}

function Chip({ evidence }: { evidence: Evidence }) {
  return (
    <span
      className={`inline-block whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium ${EVIDENCE_STYLE[evidence]}`}
    >
      {evidence === "reported" ? "reported count" : evidence}
    </span>
  );
}

function EstimateRow({ e }: { e: Estimate }) {
  const isOutput = e.level === "output";
  return (
    <div className="border-b border-gray-100 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <div className="font-medium">{e.metric}</div>
        <div className="flex items-baseline gap-3">
          <span className="text-lg font-semibold tabular-nums">
            {isOutput ? fmt(e.value) : signed(e.value)}
            {e.unit && (
              <span className="text-sm font-normal text-gray-600">
                {" "}
                {e.unit}
              </span>
            )}
          </span>
          <Chip evidence={e.evidence} />
        </div>
      </div>
      {!isOutput && (
        <p className="mt-0.5 text-xs text-gray-600">
          {e.low !== null && e.high !== null
            ? `95 % interval ${signed(e.low)} to ${signed(e.high)}. `
            : "No interval. "}
          {e.higher_is_better ? "Higher is better." : "Lower is better."}
        </p>
      )}
      <p className="mt-1 max-w-3xl text-xs text-gray-600">{e.basis}</p>
      {e.sites && e.sites.length > 1 && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs text-site">
            Each of the {e.sites.length} sites
          </summary>
          <table className="mt-1 w-full max-w-3xl text-xs">
            <thead>
              <tr className="border-b border-gray-200 text-left text-gray-500">
                <th className="py-1 font-medium">Site</th>
                <th className="py-1 font-medium">Start</th>
                <th className="py-1 text-right font-medium">Change</th>
                <th className="py-1 text-right font-medium">95 % interval</th>
                <th className="py-1 pl-3 font-medium">Verdict</th>
              </tr>
            </thead>
            <tbody>
              {e.sites.map((s) => (
                <tr key={s.site_id} className="border-b border-gray-100">
                  <td className="py-1 pr-2">
                    <Link
                      to={`/?site=${encodeURIComponent(s.site_id)}`}
                      className="text-site hover:underline"
                    >
                      {s.name}
                    </Link>
                  </td>
                  <td className="py-1 tabular-nums">{s.start_year}</td>
                  <td className="py-1 text-right tabular-nums">
                    {signed(s.value)}
                  </td>
                  <td className="py-1 text-right tabular-nums text-gray-600">
                    {s.low !== null && s.high !== null
                      ? `${signed(s.low)} to ${signed(s.high)}`
                      : "too few years"}
                  </td>
                  <td className="py-1 pl-3">{s.evidence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      {e.sites && e.sites.length === 1 && (
        <Link
          to={`/?site=${encodeURIComponent(e.sites[0].site_id)}`}
          className="mt-1 inline-block text-xs text-site hover:underline"
        >
          See {e.sites[0].name} on the map
        </Link>
      )}
    </div>
  );
}

function Tile({
  label,
  value,
  note,
}: {
  label: string;
  value: string;
  note?: string;
}) {
  return (
    <div className="rounded border border-gray-200 p-3">
      <div className="text-xs text-gray-600">{label}</div>
      <div className="mt-1 text-xl font-semibold tabular-nums">{value}</div>
      {note && <div className="mt-0.5 text-xs text-gray-500">{note}</div>}
    </div>
  );
}

type State =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; data: OrganisationProfile };

/** One organisation: what it does, and what the data says about it. */
export default function Organisation() {
  const [params] = useSearchParams();
  const id = params.get("id") ?? "";
  const [state, setState] = useState<State>({ status: "loading" });
  const [allProjects, setAllProjects] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setState({ status: "loading" });
    setAllProjects(false);
    fetchOrganisation(id)
      .then((data) => !cancelled && setState({ status: "ready", data }))
      .catch(() => !cancelled && setState({ status: "error" }));
    return () => {
      cancelled = true;
    };
  }, [id]);

  const back = (
    <Link to="/ngos" className="text-sm text-site hover:underline">
      ← Organisations
    </Link>
  );
  if (state.status !== "ready") {
    return (
      <main className="mx-auto max-w-5xl px-4 py-6">
        {back}
        <p className="mt-4 text-sm text-gray-600">
          {state.status === "loading"
            ? "Loading…"
            : "This organisation could not be loaded."}
        </p>
      </main>
    );
  }

  const {
    organisation: org,
    summary,
    estimates,
    projects,
    districts,
  } = state.data;
  const sectors = SECTOR_ORDER.filter((s) =>
    estimates.some((e) => e.sector === s),
  );
  const hasEstimate = estimates.some((e) => e.level !== "output");
  const shown = allProjects ? projects : projects.slice(0, PROJECTS_SHOWN);

  return (
    <main className="mx-auto max-w-5xl px-4 py-6">
      {back}
      <h1 className="mt-2 text-2xl font-semibold">{org.name}</h1>
      <p className="mt-1 text-sm text-gray-600">
        {[
          org.org_type
            ? (ORG_TYPE_LABEL[org.org_type] ?? org.org_type)
            : "Type not reported",
          summary.countries.map((c) => COUNTRY_LABEL[c] ?? c).join(", "),
          summary.first_year
            ? `${summary.first_year}–${Math.min(summary.last_year!, new Date().getFullYear())}`
            : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {org.same_name.length > 0 && (
        <p className="mt-1 text-xs text-gray-600">
          Also listed separately as:{" "}
          {org.same_name.map((o, i) => (
            <span key={o.id}>
              {i > 0 && ", "}
              <Link
                to={organisationPath(o.id)}
                className="text-site hover:underline"
              >
                {o.name} ({o.id})
              </Link>
            </span>
          ))}
          . Their records are not merged into this page.
        </p>
      )}

      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile
          label="Activities and projects"
          value={summary.activities.toLocaleString("en")}
        />
        <Tile
          label="Water points"
          value={summary.water_points.toLocaleString("en")}
        />
        <Tile
          label="Districts with a located activity"
          value={summary.districts.toLocaleString("en")}
        />
        <Tile
          label="Budget of its activities"
          value={summary.budget_usd ? usd(summary.budget_usd) : "–"}
          note={
            summary.budget_usd
              ? `${summary.activities_with_budget} of ${summary.activities} report one; shared with partners`
              : "none reported"
          }
        />
      </div>

      <section className="mt-8">
        <h2 className="text-lg font-semibold">What the data says</h2>
        <p className="mt-1 max-w-3xl text-sm text-gray-600">
          Counts come from registries. Estimates compare satellite measurements
          before and after a start date with a comparison area. They are
          observational: a verdict of "evidence found" means the numbers moved
          in the right direction beyond year-to-year noise, not that the
          organisation is proven to have caused it.
        </p>
        {!hasEstimate && (
          <p className="mt-3 rounded bg-gray-50 p-3 text-sm text-gray-700">
            No effect estimate is possible for this organisation yet. That needs
            a site with a known start date and a comparison ring, or located
            activities in a sector with a district outcome (forest, energy).
          </p>
        )}
        {sectors.map((sector) => (
          <div key={sector} className="mt-5">
            <h3 className="text-base font-semibold">{SECTOR_LABEL[sector]}</h3>
            {LEVELS.map((level) => {
              const rows = estimates.filter(
                (e) => e.sector === sector && e.level === level,
              );
              if (!rows.length) return null;
              return (
                <div key={level} className="mt-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                    {LEVEL_LABEL[level]}
                  </h4>
                  {rows.map((e) => (
                    <EstimateRow key={e.metric} e={e} />
                  ))}
                </div>
              );
            })}
          </div>
        ))}
      </section>

      <section className="mt-8">
        <h2 className="text-lg font-semibold">
          Projects and activities ({summary.activities.toLocaleString("en")})
        </h2>
        {summary.water_points > 0 && (
          <p className="mt-1 text-sm text-gray-600">
            The {summary.water_points.toLocaleString("en")} water points are
            counted above and shown on the map, not listed here.
          </p>
        )}
        {projects.length === 0 ? (
          <p className="mt-3 rounded bg-gray-50 p-3 text-sm text-gray-700">
            No project is listed for this organisation besides water points.
          </p>
        ) : (
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-300 text-left text-xs text-gray-500">
                  <th className="py-2 pr-3 font-medium">Project</th>
                  <th className="py-2 pr-3 font-medium">Sector</th>
                  <th className="py-2 pr-3 font-medium">Role</th>
                  <th className="py-2 pr-3 font-medium">Country</th>
                  <th className="py-2 pr-3 font-medium">Years</th>
                  <th className="py-2 pr-3 text-right font-medium">Budget</th>
                  <th className="py-2 text-right font-medium">Districts</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((p) => (
                  <tr
                    key={`${p.source}:${p.source_id}`}
                    className="border-b border-gray-100 align-top"
                  >
                    <td className="max-w-sm py-2 pr-3">
                      {p.title ?? p.source_id}
                      {p.measured_site_id && (
                        <>
                          {" "}
                          <Link
                            to={`/?site=${encodeURIComponent(p.measured_site_id)}`}
                            className="whitespace-nowrap text-xs text-site hover:underline"
                          >
                            on the map
                          </Link>
                        </>
                      )}
                    </td>
                    <td className="py-2 pr-3 text-gray-700">
                      {p.sectors.map((s) => SECTOR_LABEL[s] ?? s).join(", ")}
                    </td>
                    <td className="py-2 pr-3 text-gray-700">{p.roles}</td>
                    <td className="py-2 pr-3 text-gray-700">
                      {p.countries.map((c) => COUNTRY_LABEL[c] ?? c).join(", ")}
                    </td>
                    <td className="whitespace-nowrap py-2 pr-3 tabular-nums text-gray-700">
                      {p.start_date ? p.start_date.slice(0, 4) : "?"}
                      {p.end_date ? `–${p.end_date.slice(0, 4)}` : ""}
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {p.budget_usd ? usd(p.budget_usd) : "–"}
                    </td>
                    <td className="py-2 text-right tabular-nums">
                      {p.districts || "–"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {projects.length > PROJECTS_SHOWN && !allProjects && (
          <button
            type="button"
            onClick={() => setAllProjects(true)}
            className="mt-3 rounded border border-gray-300 px-3 py-1.5 text-sm hover:bg-gray-50"
          >
            Show all {projects.length}
            {summary.activities > projects.length ? " largest" : ""}
          </button>
        )}
        <p className="mt-2 max-w-3xl text-xs text-gray-500">
          Largest budget first. A budget is the whole activity's, in these five
          countries, and the same money is often reported by the donor and the
          implementer. "Districts" counts districts with a reported location.
        </p>
      </section>

      {districts.length > 0 && (
        <section className="mt-8">
          <h2 className="text-lg font-semibold">Where it works</h2>
          <p className="mt-1 max-w-3xl text-sm text-gray-600">
            Districts with a located activity, and the organisation's share
            there: how a district-wide result is divided between the
            organisations active in the sector. It is a sharing rule, not
            evidence of who caused what.
          </p>
          {SECTOR_ORDER.filter((s) =>
            districts.some((d) => d.sector === s),
          ).map((sector) => {
            const rows = districts.filter((d) => d.sector === sector);
            return (
              <div key={sector} className="mt-3">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                  {SECTOR_LABEL[sector]} · {rows.length} district
                  {rows.length === 1 ? "" : "s"}
                </h3>
                <p className="mt-1 text-sm text-gray-800">
                  {rows.slice(0, 30).map((d, i) => (
                    <span key={d.region_id}>
                      {i > 0 && ", "}
                      {d.name}{" "}
                      <span className="tabular-nums text-gray-500">
                        {(d.share * 100).toFixed(0)}%
                      </span>
                    </span>
                  ))}
                  {rows.length > 30 && ` and ${rows.length - 30} more`}
                </p>
              </div>
            );
          })}
        </section>
      )}
    </main>
  );
}
