import {
  ALL_HEAT_INDICATORS,
  type HeatIndicator,
} from "~/components/map/indicatorOptions";
import { Suspense, lazy, useState } from "react";
import { useSearchParams } from "react-router";

import type { OutcomeMode } from "~/components/map/palette";
import { LegalLinks } from "~/components/legal/LegalLinks";
import { MapLegend } from "~/components/map/MapLegend";
import { MapPlaceholder } from "~/components/map/MapPlaceholder";
import { TopNgos } from "~/components/map/TopNgos";
import { MapToolbar, type PickedOrg } from "~/components/map/MapToolbar";
import { SitePanel } from "~/components/map/SitePanel";
import { ErrorBoundary } from "~/components/ui/ErrorBoundary";
import { Notice } from "~/components/ui/Notice";
import { Sheet } from "~/components/ui/Sheet";
import {
  type MapWindow,
  type AoiCollection,
  fetchAois,
  type MapSector,
} from "~/lib/api";
import { APP_NAME } from "~/lib/theme";
import { useAsync } from "~/lib/useAsync";

export function meta() {
  return [{ title: `Map · ${APP_NAME}` }];
}

// The map library is large. Loading it apart from the page lets the placeholder show at once.
const MapView = lazy(() =>
  import("~/components/map/MapView").then((m) => ({ default: m.MapView })),
);

const NO_SITES: AoiCollection = { type: "FeatureCollection", features: [] };

/** What the right-hand sheet shows: an analysed site, or nothing. */
type Selection = { kind: "site"; pointId: string } | null;

export default function MapPage() {
  // The analysed sites are only visible when zoomed in, so the page does not wait for
  // them: the map and its heat maps show at once, the sites follow.
  const sites = useAsync(fetchAois, []);
  const aois = sites.status === "ready" ? sites.data : NO_SITES;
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
  const [indicators, setIndicators] =
    useState<HeatIndicator[]>(ALL_HEAT_INDICATORS);
  // /?org=<id>&name=<name> shows one organisation's activity (the "To map" link of its page)
  const linkedOrg = params.get("org");
  const [orgs, setOrgs] = useState<PickedOrg[]>(
    linkedOrg ? [{ id: linkedOrg, name: params.get("name") ?? linkedOrg }] : [],
  );
  const [showActivity, setShowActivity] = useState(true);
  const [showOutcome, setShowOutcome] = useState(true);
  const [outcomeMode, setOutcomeMode] = useState<OutcomeMode>("change");
  const [showWaterPoints, setShowWaterPoints] = useState(true);
  const [ngoOnly, setNgoOnly] = useState(false);
  const [showFinancial, setShowFinancial] = useState(true);
  const [zoomedIn, setZoomedIn] = useState(false);
  const [view, setView] = useState<MapWindow | null>(null);
  const [mapReady, setMapReady] = useState(false);

  const selectedSite = selection?.kind === "site" ? selection.pointId : null;
  const sectorOf = (pointId: string) =>
    aois.features.find((f) => f.properties.parent_point_id === pointId)
      ?.properties.sector ?? "water";

  return (
    <main className="relative h-[calc(100dvh-3.5rem)] overflow-hidden">
      <Suspense fallback={null}>
        <MapView
          aois={aois}
          selectedPointId={selectedSite}
          indicators={indicators}
          sectors={sectors}
          orgIds={orgs.map((o) => o.id)}
          startAtActivity={linkedOrg !== null}
          showActivity={showActivity}
          showOutcome={showOutcome}
          outcomeMode={outcomeMode}
          showFinancial={showFinancial}
          showWaterPoints={showWaterPoints}
          ngoOnly={ngoOnly}
          onSelect={(pointId) => setSelection({ kind: "site", pointId })}
          onDetailChange={setZoomedIn}
          onViewChange={setView}
          onReady={() => setMapReady(true)}
        />
      </Suspense>
      <MapPlaceholder gone={mapReady} />
      {/* the map has no foot: the legal links sit in its bottom left corner */}
      <LegalLinks className="theme-dark absolute bottom-2 left-3 z-10 text-muted" />

      <ErrorBoundary>
        <MapToolbar
          indicators={indicators}
          sectors={sectors}
          onIndicators={setIndicators}
          onSectors={setSectors}
          orgs={orgs}
          onOrgs={setOrgs}
        />
      </ErrorBoundary>

      {/* the column at the top right: layers, and who is active here once zoomed in.
          On a phone it sits below the search bar, which takes the whole width there. */}
      <div className="absolute right-3 top-[4.5rem] z-10 flex max-h-[calc(100%-5.25rem)] w-56 flex-col gap-2 overflow-y-auto sm:top-3 sm:max-h-[calc(100%-1.5rem)] sm:w-60">
        <ErrorBoundary>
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
        </ErrorBoundary>
        {view && (
          <ErrorBoundary>
            <TopNgos view={view} sectors={sectors} />
          </ErrorBoundary>
        )}
      </div>

      <ErrorBoundary
        resetKey={selection}
        fallback={
          <Sheet title="Could not show this" onClose={() => setSelection(null)}>
            <Notice>
              Something went wrong with this panel. Close it and click again.
            </Notice>
          </Sheet>
        }
      >
        {/* a site opened by link waits for the site list, which says what kind of site it is */}
        {selection?.kind === "site" && sites.status !== "loading" && (
          <SitePanel
            pointId={selection.pointId}
            sector={sectorOf(selection.pointId)}
            onClose={() => setSelection(null)}
          />
        )}
      </ErrorBoundary>
    </main>
  );
}
