// WPDx water points on the map: a density heatmap when zoomed out, one dot per
// point when zoomed in, coloured by whether water was available at the last visit.

import * as maplibregl from "maplibre-gl";

import { fetchWaterPoint, type WaterPointDetail } from "~/lib/api";

export const WATER_STATUS = [
  { id: "Yes", label: "Water available", color: "#00b894" },
  { id: "No", label: "No water", color: "#ec4647" },
  { id: "Unknown", label: "Status unknown", color: "#8a8a8a" },
] as const;

const SOURCE = "water-points";
const LAYERS = ["water-heat", "water-point"];
const POINTS_FROM_ZOOM = 9; // single points start to appear
const POINTS_FULL_ZOOM = 11; // single points fully visible, heatmap nearly gone

/** Heatmap colours by density (0-1): one violet hue, light to dark. */
export const HEAT_RAMP: [number, string][] = [
  [0.15, "#d6cdf8"],
  [0.4, "#a995ee"],
  [0.7, "#6a4ce2"],
  [1, "#35208f"],
];

/** Add the source and layers. Call inside map "load", before the AOI layers. */
export function addWaterPointLayers(map: maplibregl.Map) {
  // ~100k points; MapLibre fetches and indexes them in its worker.
  map.addSource(SOURCE, { type: "geojson", data: "/api/water-points" });

  // Zoomed out: density heatmap, one hue from transparent to dark.
  map.addLayer({
    id: "water-heat",
    type: "heatmap",
    source: SOURCE,
    maxzoom: POINTS_FULL_ZOOM + 1,
    paint: {
      "heatmap-weight": 1,
      // Each zoom level out packs ~4x more points into a pixel, so intensity
      // drops steeply to keep the country view from saturating.
      "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 5, 0.006, 6.5, 0.03, 8, 0.18, 9.6, 1, 11, 1.5],
      "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 5, 5, 8, 12, 11, 22],
      "heatmap-color": [
        "interpolate",
        ["linear"],
        ["heatmap-density"],
        0,
        "rgba(106, 76, 226, 0)",
        ...HEAT_RAMP.flatMap(([stop, color]) => [stop, color]),
      ] as maplibregl.ExpressionSpecification,
      "heatmap-opacity": ["interpolate", ["linear"], ["zoom"], POINTS_FROM_ZOOM, 0.8, POINTS_FULL_ZOOM + 1, 0],
    },
  });

  // Zoomed in: one dot per water point, fading in as the heatmap fades out.
  const fadeIn: maplibregl.ExpressionSpecification = [
    "interpolate", ["linear"], ["zoom"], POINTS_FROM_ZOOM, 0, POINTS_FULL_ZOOM, 1,
  ]; // prettier-ignore
  map.addLayer({
    id: "water-point",
    type: "circle",
    source: SOURCE,
    minzoom: POINTS_FROM_ZOOM,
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
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 3, 14, 6],
      "circle-opacity": fadeIn,
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": 1,
      "circle-stroke-opacity": fadeIn,
    },
  });

  map.on("click", "water-point", (e) => {
    const feature = e.features?.[0];
    if (!feature || feature.geometry.type !== "Point") return;
    const content = document.createElement("div");
    content.textContent = "Loading…";
    new maplibregl.Popup({ maxWidth: "280px" })
      .setLngLat(feature.geometry.coordinates as [number, number])
      .setDOMContent(content)
      .addTo(map);
    fetchWaterPoint(feature.properties.id)
      .then((detail) => content.replaceChildren(detailTable(detail)))
      .catch((err: Error) => (content.textContent = err.message));
  });

  map.on("mouseenter", "water-point", () => (map.getCanvas().style.cursor = "pointer"));
  map.on("mouseleave", "water-point", () => (map.getCanvas().style.cursor = ""));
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
  const status = WATER_STATUS.find((s) => s.id === d.status_id)?.label ?? d.status_id ?? "–";
  const rows: [string, string | number | null][] = [
    ["Water on last visit", status],
    ["Condition", d.status_clean],
    ["Last report", d.report_date],
    ["Installed", d.install_year],
    ["Installer", d.installer],
    ["Reported by", d.source],
    ["Classified as", d.org_type === "government" ? "Government" : "NGO / non-governmental"],
    ["Type", d.water_tech_clean ?? d.water_source_clean],
    ["Managed by", d.management_clean],
    ["District", [d.adm2, d.adm1].filter(Boolean).join(", ") || null],
    ["WPDx id", d.wpdx_id],
  ];
  const table = document.createElement("table");
  table.style.fontSize = "12px";
  table.style.color = "#1a1a1a";
  for (const [label, value] of rows) {
    const tr = table.insertRow();
    const th = document.createElement("th");
    th.textContent = label;
    th.style.cssText = "text-align:left;font-weight:500;color:#6b6b6b;padding:1px 8px 1px 0;vertical-align:top;white-space:nowrap";
    tr.appendChild(th);
    tr.insertCell().textContent = value === null || value === undefined ? "–" : String(value);
  }
  return table;
}
