import { useState } from "react";
import { Link } from "react-router";

import { Card, CardHeader } from "~/components/ui/Card";
import { Notice } from "~/components/ui/Notice";
import { Table, Td, Th } from "~/components/ui/Table";
import type { OrganisationProfile } from "~/lib/api";
import { formatNumber, formatUsd } from "~/lib/format";
import { countryLabel, sectorLabel } from "~/lib/labels";
import { sitePath } from "~/lib/paths";

const SHOWN_AT_FIRST = 15;

type Project = OrganisationProfile["projects"][number];

interface Props {
  projects: Project[];
  /** All activities of the organisation; the list holds only the largest. */
  total: number;
  waterPoints: number;
}

/** The organisation's projects and activities, largest budget first. */
export function ProjectsCard({ projects, total, waterPoints }: Props) {
  const [showAll, setShowAll] = useState(false);
  const shown = showAll ? projects : projects.slice(0, SHOWN_AT_FIRST);

  return (
    <Card>
      <CardHeader
        title={`Projects and activities · ${formatNumber(total)}`}
        description={
          waterPoints > 0
            ? `Its ${formatNumber(waterPoints)} water points are counted above and shown on the map, not listed here.`
            : undefined
        }
      />
      {projects.length === 0 ? (
        <div className="p-5">
          <Notice>
            No project is listed for this organisation besides water points.
          </Notice>
        </div>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Project</Th>
              <Th>Sector</Th>
              <Th>Role</Th>
              <Th>Country</Th>
              <Th>Years</Th>
              <Th align="right">Budget</Th>
              <Th align="right">Districts</Th>
            </tr>
          </thead>
          <tbody>
            {shown.map((p) => (
              <ProjectRow key={`${p.source}:${p.source_id}`} project={p} />
            ))}
          </tbody>
        </Table>
      )}
      <footer className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <p className="max-w-3xl text-xs text-subtle">
          Largest budget first. A budget is the whole activity's, and the same
          money is often reported by both donor and implementer. "Districts"
          counts districts with a reported location.
        </p>
        {projects.length > SHOWN_AT_FIRST && !showAll && (
          <button
            type="button"
            onClick={() => setShowAll(true)}
            className="rounded-lg border border-line px-3 py-1.5 text-sm font-medium shadow-card transition-colors hover:bg-canvas"
          >
            Show {total > projects.length ? "the largest" : "all"}{" "}
            {projects.length}
          </button>
        )}
      </footer>
    </Card>
  );
}

function ProjectRow({ project: p }: { project: Project }) {
  return (
    <tr className="transition-colors hover:bg-canvas/60">
      <Td className="max-w-sm">
        <span className="font-medium">{p.title ?? p.source_id}</span>
        {p.source_url && /^https:\/\//.test(p.source_url) && (
          <a href={p.source_url} target="_blank" rel="noopener noreferrer"
            className="ml-2 text-xs text-accent hover:underline">{p.source}</a>
        )}
        {p.location_note && <p className="mt-1 text-xs text-subtle">{p.location_note}</p>}
        {p.date_note && <p className="mt-1 text-xs text-subtle">{p.date_note}</p>}
        {p.measured_site_id && (
          <Link
            to={sitePath(p.measured_site_id)}
            className="ml-2 whitespace-nowrap text-xs font-medium text-accent hover:underline"
          >
            on the map
          </Link>
        )}
      </Td>
      <Td className="text-muted">{p.sectors.map(sectorLabel).join(", ")}</Td>
      <Td className="text-muted">{p.roles}</Td>
      <Td className="text-muted">{p.countries.map(countryLabel).join(", ")}</Td>
      <Td className="whitespace-nowrap tabular-nums text-muted">
        {p.start_date ? p.start_date.slice(0, 4) : "?"}
        {p.end_date ? `–${p.end_date.slice(0, 4)}` : ""}
      </Td>
      <Td align="right">{p.budget_usd ? formatUsd(p.budget_usd) : "–"}</Td>
      <Td align="right">{p.districts || "–"}</Td>
    </tr>
  );
}
