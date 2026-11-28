import { useState } from "react";
import { useSearchParams } from "react-router";

import { DistrictPanel } from "~/components/map/DistrictPanel";
import type { OutcomeMode } from "~/components/map/heatLayers";
import { MapLegend } from "~/components/map/MapLegend";
import { MapToolbar, type PickedOrg } from "~/components/map/MapToolbar";
import { MapView } from "~/components/map/MapView";
import { SitePanel } from "~/components/map/SitePanel";
import { fetchAois, type MapSector } from "~/lib/api";
import { APP_NAME } from "~/lib/theme";
import type { Route } from "./+types/map";

export function meta() {
  return [{ title: `Map · ${APP_NAME}` }];
}

export async function clientLoader() {
  return { aois: await fetchAois() };
}

/** What the right-hand sheet shows: an analysed site, a district, or nothing. */
type Selection =
  | { kind: "site"; pointId: string }
  | { kind: "district"; lon: number; lat: number }
  | null;

export default function MapPage({ loaderData }: Route.ComponentProps) {
  const { aois } = loaderData;
  // /?site=<id> opens a site directly (links from the organisation pages)
  const [params] = useSearchParams();
  const initialSite = params.get("site");
  const [selection, setSelection] = useState<Selection>(
    initialSite ? { kind: "site", pointId: initialSite } : null,
  );
  const [sectors, setSectors] = useState<MapSector[]>([
    "water",
    "forest",
    "energy",
    "other",
  ]);
  const [orgs, setOrgs] = useState<PickedOrg[]>([]);
  const [showActivity, setShowActivity] = useState(true);
  const [showOutcome, setShowOutcome] = useState(true);
  const [outcomeMode, setOutcomeMode] = useState<OutcomeMode>("change");
  const [showWaterPoints, setShowWaterPoints] = useState(true);
  const [ngoOnly, setNgoOnly] = useState(false);
  const [showFinancial, setShowFinancial] = useState(true);
  const [zoomedIn, setZoomedIn] = useState(false);

  const selectedSite = selection?.kind === "site" ? selection.pointId : null;
  const sectorOf = (pointId: string) =>
    aois.features.find((f) => f.properties.parent_point_id === pointId)
      ?.properties.sector ?? "water";

  return (
    <main className="relative h-[calc(100dvh-3.5rem)] overflow-hidden">
      <MapView
        aois={aois}
        selectedPointId={selectedSite}
        sectors={sectors}
        orgIds={orgs.map((o) => o.id)}
        showActivity={showActivity}
        showOutcome={showOutcome}
        outcomeMode={outcomeMode}
        showFinancial={showFinancial}
        showWaterPoints={showWaterPoints}
        ngoOnly={ngoOnly}
        onSelect={(pointId) => setSelection({ kind: "site", pointId })}
        onMapClick={(lon, lat) => setSelection({ kind: "district", lon, lat })}
        onDetailChange={setZoomedIn}
      />

      <MapToolbar
        sectors={sectors}
        onSectors={setSectors}
        orgs={orgs}
        onOrgs={setOrgs}
      />

      <MapLegend
        showActivity={showActivity}
        onShowActivity={setShowActivity}
        showOutcome={showOutcome}
        onShowOutcome={setShowOutcome}
        outcomeMode={outcomeMode}
        onOutcomeMode={setOutcomeMode}
        showFinancial={showFinancial}
        onShowFinancial={setShowFinancial}
        showWaterPoints={showWaterPoints}
        onShowWaterPoints={setShowWaterPoints}
        ngoOnly={ngoOnly}
        onNgoOnly={setNgoOnly}
        zoomedIn={zoomedIn}
      />

      {selection?.kind === "site" && (
        <SitePanel
          pointId={selection.pointId}
          sector={sectorOf(selection.pointId)}
          onClose={() => setSelection(null)}
        />
      )}
      {selection?.kind === "district" && (
        <DistrictPanel
          lon={selection.lon}
          lat={selection.lat}
          onClose={() => setSelection(null)}
        />
      )}
    </main>
  );
}
