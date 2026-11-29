import { Link } from "react-router";

import { type MapSector, type MapWindow, fetchTopNgos } from "~/lib/api";
import { plural } from "~/lib/format";
import { ngoPath } from "~/lib/paths";
import { useAsync, useDebounced } from "~/lib/useAsync";

/**
 * The NGOs with the most activity on record in the part of the map on screen. Shown once
 * zoomed in; it follows the map as it moves.
 */
export function TopNgos({
  view,
  sectors,
}: {
  view: MapWindow;
  sectors: MapSector[];
}) {
  // wait until the map has rested, so that panning does not send a request per frame
  const settled = useDebounced(view, 300);
  const sectorKey = sectors.join(",");
  const result = useAsync(
    () => fetchTopNgos(settled, sectors),
    [settled.join(","), sectorKey],
    { keepPrevious: true },
  );

  return (
    <div className="theme-dark rounded-2xl border border-line bg-surface/95 px-4 py-3 text-xs shadow-float backdrop-blur">
      <h2 className="font-medium">Most active NGOs in view</h2>
      {result.status === "loading" && (
        <p className="mt-2 text-subtle">Looking…</p>
      )}
      {result.status === "error" && (
        <p className="mt-2 text-subtle">Could not be loaded.</p>
      )}
      {result.status === "ready" &&
        (result.data.ngos.length === 0 ? (
          <p className="mt-2 text-subtle">No NGO activity on record here.</p>
        ) : (
          <ol className="mt-2 space-y-1.5">
            {result.data.ngos.map((ngo) => (
              <li key={ngo.id} className="flex items-baseline gap-2">
                <Link
                  to={ngoPath(ngo.id)}
                  className="min-w-0 flex-1 truncate font-medium hover:text-accent"
                  title={ngo.name}
                >
                  {ngo.name}
                </Link>
                <span
                  className="shrink-0 tabular-nums text-subtle"
                  title={
                    ngo.water_points
                      ? `${plural(ngo.water_points, "water point")} among them`
                      : undefined
                  }
                >
                  {ngo.activities.toLocaleString("en")}
                </span>
              </li>
            ))}
          </ol>
        ))}
      <p className="mt-2.5 text-subtle">Records in view, not size or impact.</p>
    </div>
  );
}
