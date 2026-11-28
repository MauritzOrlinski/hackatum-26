// The two heat maps, drawn on top of each other on the dark map: where the
// activity is (blue) and where measured outcomes improved most (bright orange). Where both are strong the two
// blue is drawn over the orange. The backend sends weighted points on a regular grid
// (backend/src/waterpoint/heatmap.py); the blur radius grows with the zoom so
// that neighbouring grid points always merge into one surface.

import * as maplibregl from "maplibre-gl";

import type { MapSector } from "~/lib/api";

import { DETAIL_FULL_ZOOM, DETAIL_ZOOM, EMPTY } from "./zoom";

export type HeatLayer = "activity" | "outcome";

interface HeatStyle {
  /** r, g, b of the single hue; strength is shown by opacity only, so the two mix cleanly. */
  rgb: [number, number, number];
  /** Opacity by heat density (0-1). */
  ramp: [number, number][];
  /** Blur radius in pixels at zoom 0; doubles with every zoom level, like the grid spacing. */
  radiusAtZoom0: number;
  intensity: number;
}

export const HEAT_STYLE: Record<HeatLayer, HeatStyle> = {
  activity: {
    rgb: [50, 140, 255],
    ramp: [
      [0, 0],
      [0.1, 0.18],
      [0.5, 0.5],
      [1, 0.75], // never opaque, so the outcome underneath shows through
    ],
    radiusAtZoom0: 0.4, // grid spacing 0.1 degrees = 0.14 px at zoom 0
    intensity: 0.45,
  },
  outcome: {
    rgb: [255, 122, 0],
    ramp: [
      [0, 0],
      [0.5, 0], // improved less than the median African district: not shown
      [0.75, 0.55],
      [1, 0.95],
    ],
    // Grid spacing 0.3 degrees = 0.43 px at zoom 0. The blur is over three cells wide:
    // outcomes are per district, and this melts the district edges.
    radiusAtZoom0: 1.4,
    intensity: 0.34,
  },
};

/** CSS colour of a layer at a given strength, for the legend. */
export function heatColor(layer: HeatLayer, alpha: number): string {
  return `rgba(${HEAT_STYLE[layer].rgb.join(", ")}, ${alpha})`;
}

const layerId = (layer: HeatLayer) => `heat-${layer}`;

/** How much stronger the activity is drawn when only some organisations are shown. */
const ORG_BOOST = 4;

/** What the heat maps are limited to. */
/** What the orange layer shows: improvement over time, or how well off a district is today. */
export type OutcomeMode = "change" | "wellbeing";

export interface HeatFilter {
  sectors: MapSector[];
  /** Organisation ids; empty for everyone. Applies to the activity only. */
  orgIds: string[];
  outcomeMode: OutcomeMode;
}

function dataUrl(layer: HeatLayer, filter: HeatFilter): string {
  const params = new URLSearchParams({ sectors: filter.sectors.join(",") });
  if (layer === "activity")
    for (const id of filter.orgIds) params.append("org", id);
  else params.set("mode", filter.outcomeMode);
  return `/api/heatmap/${layer}?${params}`;
}
const MAX_ZOOM = DETAIL_FULL_ZOOM + 1;

const LAYERS = ["outcome", "activity"] as const;

/** The heat data of both layers, being fetched. */
export type HeatData = Record<HeatLayer, Promise<GeoJSON.FeatureCollection>>;

/**
 * Start fetching the heat data. Called before the map exists, so that the data
 * travels while the map library and the basemap are still loading.
 */
export function fetchHeat(filter: HeatFilter): HeatData {
  const get = (layer: HeatLayer) =>
    fetch(dataUrl(layer, filter)).then((res) =>
      res.ok ? res.json() : Promise.reject(new Error(String(res.status))),
    );
  return { outcome: get("outcome"), activity: get("activity") };
}

// What each layer of a map should currently show; a slow response for an older
// filter must not overwrite a newer one.
const showing = new WeakMap<maplibregl.Map, Record<HeatLayer, string>>();

function show(map: maplibregl.Map, filter: HeatFilter, data?: HeatData) {
  const urls = showing.get(map) ?? { outcome: "", activity: "" };
  showing.set(map, urls);
  for (const layer of LAYERS) {
    const url = dataUrl(layer, filter);
    if (urls[layer] === url) continue;
    urls[layer] = url;
    const incoming =
      data?.[layer] ??
      fetch(url).then(
        (res) => res.json() as Promise<GeoJSON.FeatureCollection>,
      );
    incoming
      .then((collection) => {
        const source = map.getSource(layerId(layer));
        if (urls[layer] === url && source instanceof maplibregl.GeoJSONSource)
          source.setData(collection);
      })
      .catch(() => {
        urls[layer] = ""; // try again on the next change
      });
  }
}

/**
 * Add both heat maps under the basemap's labels, filled with `data` when it arrives.
 * Call once the style is loaded; the basemap's tiles need not be.
 */
export function addHeatLayers(
  map: maplibregl.Map,
  filter: HeatFilter,
  data?: HeatData,
) {
  const firstLabel = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
  // outcome first, so the activity is drawn over it
  for (const layer of LAYERS) {
    const style = HEAT_STYLE[layer];
    map.addSource(layerId(layer), { type: "geojson", data: EMPTY });
    map.addLayer(
      {
        id: layerId(layer),
        type: "heatmap",
        source: layerId(layer),
        maxzoom: MAX_ZOOM,
        paint: {
          "heatmap-weight": ["get", "w"],
          "heatmap-intensity": style.intensity,
          "heatmap-radius": [
            "interpolate",
            ["exponential", 2],
            ["zoom"],
            0,
            style.radiusAtZoom0,
            MAX_ZOOM,
            style.radiusAtZoom0 * 2 ** MAX_ZOOM,
          ],
          "heatmap-color": [
            "interpolate",
            ["linear"],
            ["heatmap-density"],
            ...style.ramp.flatMap(([density, alpha]) => [
              density,
              heatColor(layer, alpha),
            ]),
          ] as maplibregl.ExpressionSpecification,
          // fade out while the single sites and water points fade in
          "heatmap-opacity": [
            "interpolate",
            ["linear"],
            ["zoom"],
            DETAIL_ZOOM,
            0.9,
            MAX_ZOOM,
            0,
          ],
        },
      },
      firstLabel,
    );
  }
  show(map, filter, data);
}

/** Reload both heat maps for another choice of sectors and organisations. */
export function setHeatFilter(map: maplibregl.Map, filter: HeatFilter) {
  if (!map.getLayer(layerId("activity"))) return; // the map has not loaded yet
  show(map, filter);
  // A few organisations leave scattered cells that would hardly show at all.
  map.setPaintProperty(
    layerId("activity"),
    "heatmap-intensity",
    HEAT_STYLE.activity.intensity * (filter.orgIds.length ? ORG_BOOST : 1),
  );
}

export function setHeatLayerVisible(
  map: maplibregl.Map,
  layer: HeatLayer,
  visible: boolean,
) {
  if (map.getLayer(layerId(layer)))
    map.setLayoutProperty(
      layerId(layer),
      "visibility",
      visible ? "visible" : "none",
    );
}
