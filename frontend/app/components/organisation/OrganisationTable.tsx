import { Link } from "react-router";

import { Badge } from "~/components/ui/Badge";
import { Table, Td, Th } from "~/components/ui/Table";
import type { OrganisationRow } from "~/lib/api";
import { formatNumber } from "~/lib/format";
import {
  countryLabel,
  inSectorOrder,
  orgTypeLabel,
  sectorLabel,
} from "~/lib/labels";
import { organisationPath } from "~/lib/paths";

const MAX_COUNTRIES = 3;

/** The directory: one row per organisation, linking to its page. */
export function OrganisationTable({ rows }: { rows: OrganisationRow[] }) {
  return (
    <Table>
      <thead>
        <tr>
          <Th>Organisation</Th>
          <Th>Sectors</Th>
          <Th>Countries</Th>
          <Th align="right">Activities</Th>
          <Th align="right">Water points</Th>
          <Th align="right">Measured sites</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map((o) => (
          <tr key={o.id} className="transition-colors hover:bg-canvas/60">
            <Td>
              <Link
                to={organisationPath(o.id)}
                className="font-medium text-ink hover:text-accent hover:underline"
              >
                {o.name}
              </Link>
              {o.org_type && (
                <div className="text-xs text-subtle">
                  {orgTypeLabel(o.org_type)}
                </div>
              )}
            </Td>
            <Td>
              <div className="flex flex-wrap gap-1">
                {inSectorOrder(o.sectors).map((s) => (
                  <Badge key={s}>{sectorLabel(s)}</Badge>
                ))}
              </div>
            </Td>
            <Td className="text-muted">
              {o.countries.slice(0, MAX_COUNTRIES).map(countryLabel).join(", ")}
              {o.countries.length > MAX_COUNTRIES &&
                ` +${o.countries.length - MAX_COUNTRIES}`}
            </Td>
            <Td align="right">{formatNumber(o.activities)}</Td>
            <Td align="right">
              {o.water_points ? formatNumber(o.water_points) : "–"}
            </Td>
            <Td align="right">{o.measured_sites || "–"}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
