// Banks, ATMs, mobile money agents and similar places from OpenStreetMap: small
// yellow dots once zoomed in. OpenStreetMap is far from complete, so an empty
// area means "nothing mapped", not "no bank".

import * as maplibregl from "maplibre-gl";

import { FINANCIAL_COLOR } from "./palette";
import { DETAIL_FULL_ZOOM, DETAIL_LOAD_ZOOM, DETAIL_ZOOM, EMPTY } from "./zoom";

const LAYER = "financial-point";

const CATEGORY_LABEL: Record<string, string> = {
  bank_branch: "Bank branch",
  atm: "ATM",
  mobile_money_agent: "Mobile money agent",
  sacco: "Savings and credit cooperative",
  mfi: "Microfinance institution",
  forex: "Currency exchange",
  money_transfer: "Money transfer",
  post_office: "Post office",
};

/** Add the source and layer. Call inside map "load". */
export function addFinancialLayer(map: maplibregl.Map) {
  // fetched once, the first time the map is zoomed in far enough to show them
  map.addSource(LAYER, { type: "geojson", data: EMPTY });
  const load = () => {
    const source = map.getSource(LAYER);
    if (map.getZoom() < DETAIL_LOAD_ZOOM) return;
    if (source instanceof maplibregl.GeoJSONSource)
      source.setData("/api/financial-points");
    map.off("moveend", load);
  };
  map.on("moveend", load);
  load();
  const fadeIn: maplibregl.ExpressionSpecification = [
    "interpolate", ["linear"], ["zoom"], DETAIL_ZOOM, 0, DETAIL_FULL_ZOOM, 1,
  ]; // prettier-ignore
  map.addLayer({
    id: LAYER,
    type: "circle",
    source: LAYER,
    minzoom: DETAIL_ZOOM,
    paint: {
      "circle-color": FINANCIAL_COLOR,
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 2, 14, 5],
      "circle-opacity": fadeIn,
      "circle-stroke-color": "#0c0c0c",
      "circle-stroke-width": 1,
      "circle-stroke-opacity": fadeIn,
    },
  });
  // name and kind on hover; built from DOM nodes so names can never inject HTML
  const popup = new maplibregl.Popup({ closeButton: false, offset: 8 });
  map.on("mouseenter", LAYER, (e) => {
    const feature = e.features?.[0];
    if (!feature || feature.geometry.type !== "Point") return;
    const { category, name } = feature.properties;
    const content = document.createElement("div");
    content.style.fontSize = "12px";
    const kind = document.createElement("strong");
    kind.textContent = CATEGORY_LABEL[category] ?? category;
    content.append(kind, name ? ` · ${name}` : "");
    popup
      .setLngLat(feature.geometry.coordinates as [number, number])
      .setDOMContent(content)
      .addTo(map);
  });
  map.on("mouseleave", LAYER, () => popup.remove());
}

export function setFinancialVisible(map: maplibregl.Map, visible: boolean) {
  if (map.getLayer(LAYER))
    map.setLayoutProperty(LAYER, "visibility", visible ? "visible" : "none");
}
