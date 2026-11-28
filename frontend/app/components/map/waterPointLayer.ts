// WPDx water points on the map: one dot per point once zoomed in, coloured by
// whether water was available at the last visit. Zoomed out, the heat maps
// carry the overview.

import * as maplibregl from "maplibre-gl";

import { fetchWaterPoint, type WaterPointDetail } from "~/lib/api";

import { DETAIL_FULL_ZOOM, DETAIL_LOAD_ZOOM, DETAIL_ZOOM, EMPTY } from "./zoom";

export const WATER_STATUS = [
  { id: "Yes", label: "Water available", color: "#00b894" },
  { id: "No", label: "No water", color: "#ec4647" },
  { id: "Unknown", label: "Status unknown", color: "#8a8a8a" },
] as const;

const SOURCE = "water-points";
/** The layer of single points; a click on it opens a popup. */
export const WATER_POINT_LAYER = "water-point";
const LAYERS = [WATER_POINT_LAYER];

/** Add the source and layer. Call inside map "load", before the site layers. */
export function addWaterPointLayers(map: maplibregl.Map, orgIds: string[]) {
  // There are 440,000 points; only the ones in view are fetched, once zoomed in.
  map.addSource(SOURCE, { type: "geojson", data: EMPTY });
  wanted.set(map, orgIds);
  map.on("moveend", () => loadPointsInView(map));
  loadPointsInView(map);

  // One dot per water point, fading in while zooming in.
  const fadeIn: maplibregl.ExpressionSpecification = [
    "interpolate", ["linear"], ["zoom"], DETAIL_ZOOM, 0, DETAIL_FULL_ZOOM, 1,
  ]; // prettier-ignore
  map.addLayer({
    id: WATER_POINT_LAYER,
    type: "circle",
    source: SOURCE,
    minzoom: DETAIL_ZOOM,
    paint: {
      "circle-color": [
        "match",
        ["get", "status_id"],
        "Yes",
        WATER_STATUS[0].color,
        "No",
        WATER_STATUS[1].color,
        WATER_STATUS[2].color, // Unknown and anything else
      ],
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 2.5, 14, 6],
      "circle-opacity": fadeIn,
      "circle-stroke-color": "#0c0c0c",
      "circle-stroke-width": 1,
      "circle-stroke-opacity": fadeIn,
    },
  });

  map.on("click", WATER_POINT_LAYER, (e) => {
    const feature = e.features?.[0];
    if (!feature || feature.geometry.type !== "Point") return;
    const content = document.createElement("div");
    content.textContent = "Loading…";
    new maplibregl.Popup({ maxWidth: "300px" })
      .setLngLat(feature.geometry.coordinates as [number, number])
      .setDOMContent(content)
      .addTo(map);
    fetchWaterPoint(feature.properties.id)
      .then((detail) => content.replaceChildren(detailTable(detail)))
      .catch((err: Error) => (content.textContent = err.message));
  });

  map.on("mouseenter", WATER_POINT_LAYER, () => {
    map.getCanvas().style.cursor = "pointer";
  });
  map.on("mouseleave", WATER_POINT_LAYER, () => {
    map.getCanvas().style.cursor = "";
  });
}

// What each map shows: the organisations it is limited to, and the window already loaded.
const wanted = new WeakMap<maplibregl.Map, string[]>();
const loaded = new WeakMap<
  maplibregl.Map,
  { key: string; box: maplibregl.LngLatBounds }
>();

/** Fetch the points of the current view, unless a previous fetch already covers it. */
function loadPointsInView(map: maplibregl.Map) {
  const source = map.getSource(SOURCE);
  if (!(source instanceof maplibregl.GeoJSONSource)) return;
  if (map.getZoom() < DETAIL_LOAD_ZOOM) return;
  const orgIds = wanted.get(map) ?? [];
  const key = orgIds.join("\n");
  const view = map.getBounds();
  const have = loaded.get(map);
  if (
    have?.key === key &&
    have.box.contains(view.getSouthWest()) &&
    have.box.contains(view.getNorthEast())
  )
    return;
  // half a screen more on every side, so small moves need no new request
  const dx = (view.getEast() - view.getWest()) / 2;
  const dy = (view.getNorth() - view.getSouth()) / 2;
  const box = new maplibregl.LngLatBounds(
    [view.getWest() - dx, view.getSouth() - dy],
    [view.getEast() + dx, view.getNorth() + dy],
  );
  const params = new URLSearchParams({
    bbox: [box.getWest(), box.getSouth(), box.getEast(), box.getNorth()]
      .map((v) => v.toFixed(4))
      .join(","),
  });
  for (const id of orgIds) params.append("org", id);
  loaded.set(map, { key, box });
  source.setData(`/api/water-points?${params}`);
}

/** Show only the water points of these organisations; all points for an empty list. */
export function setWaterPointOrgs(map: maplibregl.Map, orgIds: string[]) {
  wanted.set(map, orgIds);
  loadPointsInView(map);
}

/** Hide points classified as governmental (see ORG_TYPE_SQL in the backend). */
export function setNgoOnly(map: maplibregl.Map, ngoOnly: boolean) {
  for (const layer of LAYERS) {
    if (map.getLayer(layer)) {
      map.setFilter(layer, ngoOnly ? ["==", ["get", "org_type"], "ngo"] : null);
    }
  }
}

export function setWaterPointsVisible(map: maplibregl.Map, visible: boolean) {
  for (const layer of LAYERS) {
    if (map.getLayer(layer)) {
      map.setLayoutProperty(layer, "visibility", visible ? "visible" : "none");
    }
  }
}

/** Popup body, built from DOM nodes so WPDx free text can never inject HTML. */
function detailTable(d: WaterPointDetail): HTMLElement {
  const status =
    WATER_STATUS.find((s) => s.id === d.status_id)?.label ?? d.status_id ?? "–";
  const rows: [string, string | number | null][] = [
    ["Water on last visit", status],
    ["Condition", d.status_clean],
    ["Last report", d.report_date],
    ["Installed", d.install_year],
    ["Installer", d.installer],
    ["Reported by", d.source],
    [
      "Classified as",
      d.org_type === "government" ? "Government" : "NGO / non-governmental",
    ],
    ["Type", d.water_tech_clean ?? d.water_source_clean],
    ["Managed by", d.management_clean],
    ["District", [d.adm2, d.adm1].filter(Boolean).join(", ") || null],
    ["WPDx id", d.wpdx_id],
  ];
  const table = document.createElement("table");
  table.className = "wp-popup"; // styled in app.css
  for (const [label, value] of rows) {
    const tr = table.insertRow();
    const th = document.createElement("th");
    th.textContent = label;
    tr.appendChild(th);
    tr.insertCell().textContent =
      value === null || value === undefined ? "–" : String(value);
  }
  return table;
}
