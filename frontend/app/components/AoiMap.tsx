import type { FeatureCollection } from "geojson";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
// MapLibre 6 looks for its worker file next to its own module, which does not
// exist once Vite has bundled the app. Let Vite build the worker and pass its URL.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useRef } from "react";

import {
  addWaterPointLayers,
  setNgoOnly,
  setWaterPointsVisible,
} from "~/components/waterPointLayer";
import type { AoiCollection } from "~/lib/api";

maplibregl.setWorkerUrl(workerUrl);

const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
const SITE_COLOR = "#257de0";
const CONTROL_COLOR = "#f47230";

interface Props {
  aois: AoiCollection;
  selectedPointId: string | null;
  showWaterPoints: boolean;
  ngoOnly: boolean;
  onSelect: (pointId: string) => void;
  /** A click on the map that hit neither a site nor a water point. */
  onMapClick: (lon: number, lat: number) => void;
}

/** Full-screen map: WPDx water points, plus per analysed point a filled site and an outlined control ring. */
export function AoiMap({
  aois,
  selectedPointId,
  showWaterPoints,
  ngoOnly,
  onSelect,
  onMapClick,
}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const selectedAtMount = useRef(selectedPointId);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const onMapClickRef = useRef(onMapClick);
  onMapClickRef.current = onMapClick;
  const showWaterPointsRef = useRef(showWaterPoints);
  showWaterPointsRef.current = showWaterPoints;
  const ngoOnlyRef = useRef(ngoOnly);
  ngoOnlyRef.current = ngoOnly;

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
    map.addControl(
      new maplibregl.NavigationControl({ showCompass: false }),
      "top-left",
    );
    map.addControl(
      new maplibregl.ScaleControl({ unit: "metric" }),
      "bottom-left",
    );

    const sites = aois.features.filter((f) => f.properties.kind === "site");
    // A 1 km disc is invisible at country zoom, so each site also gets a dot.
    const centres: FeatureCollection = {
      type: "FeatureCollection",
      features: sites.map((f) => ({
        type: "Feature",
        geometry: {
          type: "Point",
          coordinates: [f.properties.lon, f.properties.lat],
        },
        properties: f.properties,
      })),
    };

    map.on("load", () => {
      addWaterPointLayers(map); // first, so the AOI layers draw on top
      setWaterPointsVisible(map, showWaterPointsRef.current);
      setNgoOnly(map, ngoOnlyRef.current);

      map.addSource("aois", { type: "geojson", data: aois });
      map.addSource("centres", { type: "geojson", data: centres });

      map.addLayer({
        id: "control-outline",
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
        minzoom: 7, // with many sites, names would cover the map when zoomed out
        layout: {
          "text-field": ["get", "name"],
          "text-font": ["Noto Sans Regular"],
          "text-size": 12,
          "text-offset": [0, 1.2],
          "text-anchor": "top",
        },
        paint: {
          "text-color": "#1a1a1a",
          "text-halo-color": "#ffffff",
          "text-halo-width": 1.5,
        },
      });

      map.on("click", (e) => {
        const layers = ["site-fill", "site-dot", "water-point"].filter((l) =>
          map.getLayer(l),
        );
        if (map.queryRenderedFeatures(e.point, { layers }).length === 0) {
          onMapClickRef.current(e.lngLat.lng, e.lngLat.lat);
        }
      });

      for (const layer of ["site-fill", "site-dot"]) {
        map.on("click", layer, (e) => {
          const id = e.features?.[0]?.properties?.parent_point_id;
          if (id) onSelectRef.current(id);
        });
        map.on(
          "mouseenter",
          layer,
          () => (map.getCanvas().style.cursor = "pointer"),
        );
        map.on("mouseleave", layer, () => (map.getCanvas().style.cursor = ""));
      }

      if (sites.length && !selectedAtMount.current) {
        const bounds = new maplibregl.LngLatBounds();
        sites.forEach((f) =>
          bounds.extend([f.properties.lon, f.properties.lat]),
        );
        map.fitBounds(bounds, { padding: 80, maxZoom: 11, duration: 0 });
      }
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [aois]);

  useEffect(() => {
    const map = mapRef.current;
    if (map?.isStyleLoaded()) setWaterPointsVisible(map, showWaterPoints);
  }, [showWaterPoints]);

  useEffect(() => {
    const map = mapRef.current;
    if (map?.isStyleLoaded()) setNgoOnly(map, ngoOnly);
  }, [ngoOnly]);

  // Zoom to the selected point so its site and control ring fill the view.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !selectedPointId) return;
    const site = aois.features.find(
      (f) =>
        f.properties.parent_point_id === selectedPointId &&
        f.properties.kind === "site",
    );
    if (!site) return;
    // The comparison ring encloses the site; fit the view to its outer boundary.
    // (Forest projects are far larger than the 5 km ring of a well.)
    const ring =
      aois.features.find(
        (f) =>
          f.properties.parent_point_id === selectedPointId &&
          f.properties.kind === "control",
      ) ?? site;
    const bounds = new maplibregl.LngLatBounds();
    const polygons =
      ring.geometry.type === "Polygon"
        ? [ring.geometry.coordinates]
        : ring.geometry.coordinates;
    for (const polygon of polygons)
      for (const [x, y] of polygon[0]) bounds.extend([x, y]);
    map.fitBounds(
      bounds,
      // keep the AOI clear of the side panel (max-w-md = 448 px) on wide screens
      {
        padding: {
          top: 40,
          bottom: 40,
          left: 40,
          right: window.innerWidth > 900 ? 488 : 40,
        },
        duration: 800,
      },
    );
  }, [aois, selectedPointId]);

  return <div ref={container} className="h-full w-full" />;
}
