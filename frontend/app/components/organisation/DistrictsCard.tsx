import { Card, CardHeader } from "~/components/ui/Card";
import { Eyebrow } from "~/components/ui/Sheet";
import type { OrganisationProfile } from "~/lib/api";
import { formatPercent, plural } from "~/lib/format";
import { inSectorOrder, sectorLabel } from "~/lib/labels";

const MAX_DISTRICTS = 30;

/** Districts with a located activity, by sector, with the organisation's share in each. */
export function DistrictsCard({
  districts,
}: {
  districts: OrganisationProfile["districts"];
}) {
  return (
    <Card>
      <CardHeader
        title="Where it works"
        description="Districts with a located activity, and the organisation's share there: how a district-wide result is divided between the organisations active in the sector. It is a sharing rule, not evidence of who caused what."
      />
      <div className="space-y-5 px-5 py-5">
        {inSectorOrder(districts.map((d) => d.sector)).map((sector) => {
          const rows = districts.filter((d) => d.sector === sector);
          return (
            <div key={sector}>
              <Eyebrow>
                {sectorLabel(sector)} · {plural(rows.length, "district")}
              </Eyebrow>
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {rows.slice(0, MAX_DISTRICTS).map((d) => (
                  <li
                    key={d.region_id}
                    className="rounded-lg bg-canvas px-2.5 py-1 text-sm"
                  >
                    {d.name}{" "}
                    <span className="tabular-nums text-subtle">
                      {formatPercent(d.share)}
                    </span>
                  </li>
                ))}
                {rows.length > MAX_DISTRICTS && (
                  <li className="px-1 py-1 text-sm text-subtle">
                    and {rows.length - MAX_DISTRICTS} more
                  </li>
                )}
              </ul>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
