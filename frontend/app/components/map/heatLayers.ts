// The two heat maps, drawn on top of each other on the dark map: where the
// activity is (blue) and where measured outcomes improved most (bright orange). Where both are strong the two
// blue is drawn over the orange. The backend sends weighted points on a regular grid
// (backend/src/waterpoint/heatmap.py); the blur radius grows with the zoom so
// that neighbouring grid points always merge into one surface.

import * as maplibregl from "maplibre-gl";

import type { MapSector } from "~/lib/api";

import {
  HEAT_STYLE,
  type HeatLayer,
  NATIONAL_MODES,
  NATIONAL_NO_DATA,
  NATIONAL_RAMP,
  type NationalMode,
  type OutcomeMode,
  heatColor,
  isNationalMode,
} from "./palette";
import { DETAIL_FULL_ZOOM, DETAIL_ZOOM, EMPTY } from "./zoom";

const layerId = (layer: HeatLayer) => `heat-${layer}`;

/** How much stronger the activity is drawn when only some organisations are shown. */
const ORG_BOOST = 4;

/** What the heat maps are limited to. */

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
  // a national indicator is drawn by its own layer; the heat underneath stays the wellbeing one
  else
    params.set(
      "mode",
      isNationalMode(filter.outcomeMode) ? "wellbeing" : filter.outcomeMode,
    );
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

/**
 * A national indicator as filled countries, the same value in every province of a country.
 * Added the first time it is shown; the four of them are not needed for the first picture.
 */
function addNationalLayer(map: maplibregl.Map, mode: NationalMode) {
  const lowerIsBetter = mode === "under_five_mortality";
  const [worse, middle, better] = NATIONAL_RAMP;
  // percentages run from 0 to 100; child mortality from 150 per 1,000 (or more) down to 0
  const top = lowerIsBetter ? 150 : 100;
  map.addSource(mode, {
    type: "geojson",
    data: `/api/heatmap/outcome?mode=${mode}`,
  });
  map.addLayer(
    {
      id: mode,
      type: "fill",
      source: mode,
      paint: {
        "fill-color": [
          "case",
          ["==", ["get", "value"], null],
          NATIONAL_NO_DATA,
          [
            "interpolate",
            ["linear"],
            ["get", "value"],
            0,
            lowerIsBetter ? better : worse,
            top / 2,
            middle,
            top,
            lowerIsBetter ? worse : better,
          ],
        ],
        "fill-opacity": 0.8,
      },
    },
    map.getStyle().layers.find((l) => l.type === "symbol")?.id,
  );
}

/**
 * Show or hide a heat map. For the outcome, `mode` says what is shown instead of the heat
 * when it is a national indicator.
 */
export function setHeatLayerVisible(
  map: maplibregl.Map,
  layer: HeatLayer,
  visible: boolean,
  mode: OutcomeMode = "change",
) {
  if (!map.getLayer(layerId(layer))) return; // the map has not loaded yet
  const national = layer === "outcome" && isNationalMode(mode);
  if (layer === "outcome") {
    if (visible && national && !map.getLayer(mode)) addNationalLayer(map, mode);
    for (const other of NATIONAL_MODES.filter((m) => map.getLayer(m)))
      map.setLayoutProperty(
        other,
        "visibility",
        visible && other === mode ? "visible" : "none",
      );
  }
  map.setLayoutProperty(
    layerId(layer),
    "visibility",
    visible && !national ? "visible" : "none",
  );
}
