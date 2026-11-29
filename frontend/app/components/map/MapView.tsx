import type { HeatIndicator } from "./indicatorOptions";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
// MapLibre 6 looks for its worker file next to its own module, which does not
// exist once Vite has bundled the app. Let Vite build the worker and pass its URL.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useRef } from "react";

import { SHEET_CLEARANCE_PX } from "~/components/ui/Sheet";
import type { AoiCollection, MapSector, MapWindow } from "~/lib/api";

import {
  addHeatLayers,
  fetchHeat,
  setHeatFilter,
  setHeatLayerVisible,
} from "./heatLayers";
import {
  SITE_CLICK_LAYERS,
  addSiteLayers,
  boundsOfSite,
  setSites,
} from "./siteLayers";
import { addFinancialLayer, setFinancialVisible } from "./financialLayer";
import { addLandLayer } from "./landLayer";
import type { OutcomeMode } from "./palette";
import { AFRICA, AFRICA_PADDING, DETAIL_ZOOM } from "./zoom";
import {
  addWaterPointLayers,
  setNgoOnly,
  setWaterPointOrgs,
  setWaterPointsVisible,
} from "./waterPointLayer";

maplibregl.setWorkerUrl(workerUrl);

const BASEMAP = "https://tiles.openfreemap.org/styles/dark";

/**
 * Limit the map to Africa: zoomed out all the way, the whole continent fits the
 * window, and the map cannot be moved beyond that frame. With `reset` the map also
 * goes to that view; otherwise it returns to where it was (after a window resize).
 */
function lockToAfrica(map: maplibregl.Map, reset: boolean) {
  const before = { center: map.getCenter(), zoom: map.getZoom() };
  map.setMaxBounds(null);
  map.setMinZoom(0);
  const whole = map.cameraForBounds(AFRICA, { padding: AFRICA_PADDING });
  if (!whole) return;
  map.jumpTo(whole);
  map.setMaxBounds(map.getBounds()); // exactly what is visible now
  map.setMinZoom(map.getZoom());
  if (!reset) map.jumpTo(before);
}

interface Props {
  aois: AoiCollection;
  selectedPointId: string | null;
  /** Sectors included in the heat maps. */
  sectors: MapSector[];
  indicators: HeatIndicator[];
  /** Show only the activity and water points of these organisations; empty for everyone. */
  orgIds: string[];
  /** Start zoomed to the activity shown, not on the whole continent. */
  startAtActivity?: boolean;
  showActivity: boolean;
  showOutcome: boolean;
  outcomeMode: OutcomeMode;
  showFinancial: boolean;
  showWaterPoints: boolean;
  ngoOnly: boolean;
  onSelect: (pointId: string) => void;
  /** Called when single sites and water points become visible or disappear. */
  onDetailChange: (zoomedIn: boolean) => void;
  /** The part of the map on screen while zoomed in, after each move; null when zoomed out. */
  onViewChange: (view: MapWindow | null) => void;
  /** Called once, when the map has drawn its first picture of Africa. */
  onReady: () => void;
}

/** The latest value of a prop, readable from map event handlers set up once. */
function useLatest<T>(value: T) {
  const ref = useRef(value);
  ref.current = value;
  return ref;
}

/** The map: the two heat maps at the bottom, then water points, then the analysed sites. */
export function MapView({
  aois,
  selectedPointId,
  indicators,
  sectors,
  orgIds,
  startAtActivity = false,
  showActivity,
  showOutcome,
  outcomeMode,
  showFinancial,
  showWaterPoints,
  ngoOnly,
  onSelect,
  onDetailChange,
  onViewChange,
  onReady,
}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const onSelectRef = useLatest(onSelect);
  const onDetailChangeRef = useLatest(onDetailChange);
  const onViewChangeRef = useLatest(onViewChange);
  const onReadyRef = useLatest(onReady);
  const filterRef = useLatest({
    sectors,
    orgIds,
    outcomeMode,
    indicators,
  });
  const showActivityRef = useLatest(showActivity);
  const showOutcomeRef = useLatest(showOutcome);
  const showWaterPointsRef = useLatest(showWaterPoints);
  const showFinancialRef = useLatest(showFinancial);
  const ngoOnlyRef = useLatest(ngoOnly);
  const aoisRef = useLatest(aois);

  useEffect(() => {
    if (!container.current) return;
    // asked for first: the data travels while the map and its basemap load
    const heat = fetchHeat(filterRef.current);
    const map = new maplibregl.Map({
      container: container.current,
      style: BASEMAP,
      center: [17, 2],
      zoom: 3,
    });
    mapRef.current = map;
    lockToAfrica(map, true);
    if (startAtActivity) {
      heat.activity
        .then((cells) => {
          const points = cells.features.flatMap((f) =>
            f.geometry.type === "Point" ? [f.geometry.coordinates] : [],
          );
          if (points.length === 0 || mapRef.current !== map) return;
          const bounds = new maplibregl.LngLatBounds();
          for (const [lon, lat] of points) bounds.extend([lon, lat]);
          // not closer than the heat map is drawn at: one cell alone would zoom past it
          map.fitBounds(bounds, {
            padding: 120,
            maxZoom: DETAIL_ZOOM - 2,
            duration: 0,
          });
        })
        .catch(() => {}); // the continent stays in view
    }
    let zoomedIn = false;
    map.on("zoom", () => {
      if (map.getZoom() >= DETAIL_ZOOM !== zoomedIn) {
        zoomedIn = !zoomedIn;
        onDetailChangeRef.current(zoomedIn);
      }
    });
    map.on("moveend", () => {
      if (map.getZoom() < DETAIL_ZOOM) return onViewChangeRef.current(null);
      const b = map.getBounds();
      const round = (v: number) => Math.round(v * 1000) / 1000;
      onViewChangeRef.current([
        round(b.getWest()),
        round(b.getSouth()),
        round(b.getEast()),
        round(b.getNorth()),
      ]);
    });
    map.on("resize", () => lockToAfrica(map, false));
    if (import.meta.env.DEV) Object.assign(window, { __map: map }); // handy in the console
    map.addControl(
      new maplibregl.NavigationControl({ showCompass: false }),
      "bottom-right", // the top left belongs to the search bar
    );
    map.addControl(
      new maplibregl.ScaleControl({ unit: "metric" }),
      "bottom-right",
    );

    // Our layers go in as soon as the basemap's style is known. Waiting for "load" would
    // mean waiting for all of its tiles, which take several seconds.
    map.once("style.load", () => {
      // the dark basemap names every province, which clutters the view of a continent
      if (map.getLayer("place_state"))
        map.setLayerZoomRange("place_state", 6, 12);
      addLandLayer(map, () => onReadyRef.current()); // then the placeholder can go
      addHeatLayers(map, filterRef.current, heat);
      setHeatLayerVisible(map, "activity", showActivityRef.current);
      setHeatLayerVisible(map, "outcome", showOutcomeRef.current);
      addWaterPointLayers(map, filterRef.current.orgIds); // before the site layers, which draw on top
      addFinancialLayer(map);
      setFinancialVisible(map, showFinancialRef.current);
      setWaterPointsVisible(map, showWaterPointsRef.current);
      setNgoOnly(map, ngoOnlyRef.current);
      addSiteLayers(map, aoisRef.current);

      for (const layer of SITE_CLICK_LAYERS) {
        map.on("click", layer, (e) => {
          const id = e.features?.[0]?.properties?.parent_point_id;
          if (id) onSelectRef.current(id);
        });
        map.on("mouseenter", layer, () => {
          map.getCanvas().style.cursor = "pointer";
        });
        map.on("mouseleave", layer, () => {
          map.getCanvas().style.cursor = "";
        });
      }
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
    // The map is created once; everything else reaches it through refs and the effects below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The sites are loaded after the page, so that the map does not wait for them.
  useEffect(() => {
    const map = mapRef.current;
    if (map) setSites(map, aois);
  }, [aois]);

  // The lists are new arrays on every render; their contents decide.
  const indicatorKey = indicators.join(",");
  const sectorKey = sectors.join(",");
  const orgKey = orgIds.join("\n");
  useEffect(() => {
    const map = mapRef.current;
    if (map) setHeatFilter(map, filterRef.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sectorKey, orgKey, outcomeMode, indicatorKey]);

  useEffect(() => {
    const map = mapRef.current;
    if (map) setWaterPointOrgs(map, filterRef.current.orgIds);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgKey]);

  useEffect(() => {
    const map = mapRef.current;
    if (map) setHeatLayerVisible(map, "activity", showActivity);
  }, [showActivity]);

  useEffect(() => {
    const map = mapRef.current;
    if (map) setHeatLayerVisible(map, "outcome", showOutcome);
  }, [showOutcome]);

  useEffect(() => {
    const map = mapRef.current;
    if (map) setFinancialVisible(map, showFinancial);
  }, [showFinancial]);

  useEffect(() => {
    const map = mapRef.current;
    if (map) setWaterPointsVisible(map, showWaterPoints);
  }, [showWaterPoints]);

  useEffect(() => {
    const map = mapRef.current;
    if (map) setNgoOnly(map, ngoOnly);
  }, [ngoOnly]);

  // Zoom to the selected site so it and its comparison ring fill the view.
  useEffect(() => {
    const map = mapRef.current;
    const bounds = selectedPointId && boundsOfSite(aois, selectedPointId);
    if (!map || !bounds) return;
    const wide = window.innerWidth > 900; // the sheet covers the right side
    map.fitBounds(bounds, {
      padding: {
        top: 40,
        bottom: 40,
        left: 40,
        right: wide ? SHEET_CLEARANCE_PX : 40,
      },
      duration: 800,
    });
  }, [aois, selectedPointId]);

  return <div ref={container} className="map-dark h-full w-full" />;
}
