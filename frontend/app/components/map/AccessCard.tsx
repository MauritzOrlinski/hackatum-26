import { Eyebrow } from "~/components/ui/Sheet";
import type { HealthAccess } from "~/lib/api";
import { formatPercent } from "~/lib/format";

/** "2 h 23 min", "45 min", or a dash for no value. */
function duration(minutes: number | null): string {
  if (minutes === null) return "–";
  const whole = Math.round(minutes);
  return whole < 60
    ? `${whole} min`
    : `${Math.floor(whole / 60)} h ${whole % 60} min`;
}

/** Walking time from the site to the nearest health facility, three estimates side by side. */
export function AccessCard({ access }: { access: HealthAccess }) {
  const rows: [string, string, string][] = [
    [
      "Travel-time model",
      duration(access.grid_walk_min),
      `On foot, 2019 model. By vehicle: ${duration(access.grid_motor_min)}`,
    ],
    [
      "Shortest route",
      duration(access.shortest_walk_min),
      access.on_network
        ? "Along the roads and paths mapped today"
        : "The site is too far from any mapped road",
    ],
    [
      "Random walk",
      access.walk_probability === null
        ? "–"
        : `${formatPercent(access.walk_probability)} arrive`,
      access.walk_min === null
        ? "No walk reached a facility"
        : `Those that arrive wander ${duration(access.walk_min)}`,
    ],
  ];
  return (
    <section>
      <Eyebrow>Walk to the nearest health facility</Eyebrow>
      <dl className="mt-3 divide-y divide-line rounded-xl border border-line">
        {rows.map(([label, value, note]) => (
          <div key={label} className="flex items-baseline gap-3 px-3.5 py-2.5">
            <dt className="w-32 shrink-0 text-sm text-muted">{label}</dt>
            <dd className="min-w-0">
              <span className="text-sm font-semibold tabular-nums">
                {value}
              </span>
              <span className="block text-xs text-subtle">{note}</span>
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-xs text-subtle">
        {access.n_facilities} facilities known within 12 km. The network
        estimates depend on how completely the area is mapped.
      </p>
    </section>
  );
}
