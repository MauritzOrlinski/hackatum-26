import type { FeatureCollection } from "geojson";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef } from "react";

import type { AoiCollection } from "~/lib/api";

const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
const SITE_COLOR = "#257de0";
const CONTROL_COLOR = "#f47230";

interface Props {
  aois: AoiCollection;
  selectedPointId: string | null;
  onSelect: (pointId: string) => void;
}

/** Full-screen map: sites filled, control rings outlined, a dot per site at low zoom. */
export function AoiMap({ aois, selectedPointId, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    if (!container.current) return;
    const map = new maplibregl.Map({
      container: container.current,
      style: BASEMAP,
      center: [32.5, 1.5],
      zoom: 6,
    });
    mapRef.current = map;
    if (import.meta.env.DEV) Object.assign(window, { __map: map }); // handy in the console
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");

    const sites = aois.features.filter((f) => f.properties.kind === "site");
    // A 1 km disc is invisible at country zoom, so each site also gets a dot.
    const centres: FeatureCollection = {
      type: "FeatureCollection",
      features: sites.map((f) => ({
        type: "Feature",
        geometry: { type: "Point", coordinates: [f.properties.lon, f.properties.lat] },
        properties: f.properties,
      })),
    };

    map.on("load", () => {
      map.addSource("aois", { type: "geojson", data: aois });
      map.addSource("centres", { type: "geojson", data: centres });

      map.addLayer({
        id: "control-outline",
        type: "line",
        source: "aois",
        filter: ["==", ["get", "kind"], "control"],
        paint: { "line-color": CONTROL_COLOR, "line-width": 2, "line-dasharray": [3, 2] },
      });
      map.addLayer({
        id: "site-fill",
        type: "fill",
        source: "aois",
        filter: ["==", ["get", "kind"], "site"],
        paint: { "fill-color": SITE_COLOR, "fill-opacity": 0.35 },
      });
      map.addLayer({
        id: "site-outline",
        type: "line",
        source: "aois",
        filter: ["==", ["get", "kind"], "site"],
        paint: { "line-color": SITE_COLOR, "line-width": 2 },
      });
      map.addLayer({
        id: "site-dot",
        type: "circle",
        source: "centres",
        maxzoom: 10,
        paint: {
          "circle-radius": 7,
          "circle-color": SITE_COLOR,
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2,
        },
      });
      map.addLayer({
        id: "site-label",
        type: "symbol",
        source: "centres",
        layout: {
          "text-field": ["get", "name"],
          "text-font": ["Noto Sans Regular"],
          "text-size": 12,
          "text-offset": [0, 1.2],
          "text-anchor": "top",
        },
        paint: { "text-color": "#1a1a1a", "text-halo-color": "#ffffff", "text-halo-width": 1.5 },
      });

      for (const layer of ["site-fill", "site-dot"]) {
        map.on("click", layer, (e) => {
          const id = e.features?.[0]?.properties?.parent_point_id;
          if (id) onSelectRef.current(id);
        });
        map.on("mouseenter", layer, () => (map.getCanvas().style.cursor = "pointer"));
        map.on("mouseleave", layer, () => (map.getCanvas().style.cursor = ""));
      }

      if (sites.length) {
        const bounds = new maplibregl.LngLatBounds();
        sites.forEach((f) => bounds.extend([f.properties.lon, f.properties.lat]));
        map.fitBounds(bounds, { padding: 80, maxZoom: 11, duration: 0 });
      }
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [aois]);

  // Zoom to the selected point so its site and control ring fill the view.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !selectedPointId) return;
    const site = aois.features.find(
      (f) => f.properties.parent_point_id === selectedPointId && f.properties.kind === "site",
    );
    if (!site) return;
    const { lon, lat } = site.properties;
    const dLat = 5.5 / 111; // a little more than the 5 km control radius
    const dLon = dLat / Math.cos((lat * Math.PI) / 180);
    map.fitBounds(
      [
        [lon - dLon, lat - dLat],
        [lon + dLon, lat + dLat],
      ],
      // keep the AOI clear of the side panel (max-w-md = 448 px) on wide screens
      { padding: { top: 40, bottom: 40, left: 40, right: window.innerWidth > 900 ? 488 : 40 }, duration: 800 },
    );
  }, [aois, selectedPointId]);

  return <div ref={container} className="h-full w-full" />;
}
