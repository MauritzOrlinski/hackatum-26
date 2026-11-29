import { EvidenceBadge } from "~/components/organisation/EvidenceBadge";
import type { Estimate } from "~/lib/api";
import { formatAdaptive, formatSigned } from "~/lib/format";
import { sectorLabel } from "~/lib/labels";

/** What each kind of estimate compares, in a few words. */
const COMPARED_WITH: Record<Exclude<Estimate["level"], "output">, string> = {
  peers: "against other organisations' points nearby",
  site: "at its sites, against the area around them",
  district: "in its districts, against the rest of the country",
};

/**
 * The short version of what the data says about an NGO: how many of its projects work
 * (shares counted in a registry), and the impact estimates with their verdict.
 */
export function ImpactSummary({ estimates }: { estimates: Estimate[] }) {
  // a share counted in a registry, such as water points that had water at the last visit
  const successRates = estimates.filter(
    (e) => e.level === "output" && e.unit === "%",
  );
  const impact = estimates.filter((e) => e.level !== "output");
  const found = impact.filter((e) => e.evidence === "evidence found").length;

  if (successRates.length === 0 && impact.length === 0) {
    return (
      <p className="p-5 text-sm text-muted">
        No measured outcomes for this NGO yet.
      </p>
    );
  }
  return (
    <div className="divide-y divide-line">
      {successRates.map((e) => (
        <Row
          key={e.metric}
          label={e.metric}
          note={`${sectorLabel(e.sector)} · success rate`}
          value={`${formatAdaptive(e.value)}%`}
        />
      ))}
      {impact.map((e) => (
        <Row
          key={e.sector + e.level + e.metric}
          label={e.metric}
          note={`${sectorLabel(e.sector)} · ${COMPARED_WITH[e.level as keyof typeof COMPARED_WITH]}`}
          value={`${formatSigned(e.value)} ${e.unit}`}
          badge={<EvidenceBadge evidence={e.evidence} />}
        />
      ))}
      {impact.length > 0 && (
        <p className="px-5 py-3 text-xs text-subtle">
          Evidence found in {found} of {impact.length}{" "}
          {impact.length === 1 ? "estimate" : "estimates"}. They compare
          outcomes, they do not prove the NGO caused them.
        </p>
      )}
    </div>
  );
}

function Row({
  label,
  note,
  value,
  badge,
}: {
  label: string;
  note: string;
  value: string;
  badge?: React.ReactNode;
}) {
  return (
    <div className="flex items-center gap-4 px-5 py-3">
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium">{label}</div>
        <div className="text-xs text-subtle">{note}</div>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <span className="text-sm font-semibold tabular-nums">{value}</span>
        {badge}
      </div>
    </div>
  );
}
