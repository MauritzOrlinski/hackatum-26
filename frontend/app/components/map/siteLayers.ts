// Analysed sites on the map: a filled site, a dashed comparison ring, and a
// dot with a name so a small site can be found. All appear from DETAIL_ZOOM on.

import type { FeatureCollection } from "geojson";
import * as maplibregl from "maplibre-gl";

import type { AoiCollection } from "~/lib/api";
import {
  CONTROL_COLOR,
  MAP_HALO,
  MAP_LABEL,
  SITE_COLOR,
  SURFACE,
} from "~/lib/theme";

import { DETAIL_ZOOM } from "./zoom";

type AoiFeature = AoiCollection["features"][number];

/** Layers on which a click selects a site. */
export const SITE_CLICK_LAYERS = ["site-fill", "site-dot"];

const sitesOf = (aois: AoiCollection) =>
  aois.features.filter((f) => f.properties.kind === "site");

/** Add the sources and layers. Call inside map "load". */
export function addSiteLayers(map: maplibregl.Map, aois: AoiCollection) {
  // A 1 km disc is invisible at country zoom, so each site also gets a dot.
  const centres: FeatureCollection = {
    type: "FeatureCollection",
    features: sitesOf(aois).map((f) => ({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [f.properties.lon, f.properties.lat],
      },
      properties: f.properties,
    })),
  };
  map.addSource("aois", { type: "geojson", data: aois });
  map.addSource("centres", { type: "geojson", data: centres });

  map.addLayer({
    id: "control-outline",
    minzoom: DETAIL_ZOOM,
    type: "line",
    source: "aois",
    filter: ["==", ["get", "kind"], "control"],
    paint: {
      "line-color": CONTROL_COLOR,
      "line-width": 2,
      "line-dasharray": [3, 2],
    },
  });
  map.addLayer({
    id: "site-fill",
    minzoom: DETAIL_ZOOM,
    type: "fill",
    source: "aois",
    filter: ["==", ["get", "kind"], "site"],
    paint: { "fill-color": SITE_COLOR, "fill-opacity": 0.3 },
  });
  map.addLayer({
    id: "site-outline",
    minzoom: DETAIL_ZOOM,
    type: "line",
    source: "aois",
    filter: ["==", ["get", "kind"], "site"],
    paint: { "line-color": SITE_COLOR, "line-width": 2 },
  });
  map.addLayer({
    id: "site-dot",
    minzoom: DETAIL_ZOOM,
    type: "circle",
    source: "centres",
    maxzoom: 12,
    paint: {
      "circle-radius": 6,
      "circle-color": SITE_COLOR,
      "circle-stroke-color": SURFACE,
      "circle-stroke-width": 2,
    },
  });
  map.addLayer({
    id: "site-label",
    type: "symbol",
    source: "centres",
    minzoom: DETAIL_ZOOM,
    layout: {
      "text-field": ["get", "name"],
      "text-font": ["Noto Sans Regular"],
      "text-size": 12,
      "text-offset": [0, 1.2],
      "text-anchor": "top",
    },
    paint: {
      "text-color": MAP_LABEL,
      "text-halo-color": MAP_HALO,
      "text-halo-width": 1.5,
    },
  });
}

/**
 * Bounds of one site including its comparison ring, which encloses it.
 * (Forest projects are far larger than the 5 km ring of a well.)
 */
export function boundsOfSite(aois: AoiCollection, pointId: string) {
  const parts = aois.features.filter(
    (f) => f.properties.parent_point_id === pointId,
  );
  const outer: AoiFeature | undefined =
    parts.find((f) => f.properties.kind === "control") ?? parts[0];
  if (!outer) return null;
  const polygons =
    outer.geometry.type === "Polygon"
      ? [outer.geometry.coordinates]
      : outer.geometry.coordinates;
  const bounds = new maplibregl.LngLatBounds();
  for (const polygon of polygons)
    for (const [lon, lat] of polygon[0]) bounds.extend([lon, lat]);
  return bounds;
}
