// Africa as a plain shape inside the map, under everything else. The basemap's own land
// arrives tile by tile over several seconds; until then this keeps the continent visible,
// continuing the placeholder that was on screen before the map.

import * as maplibregl from "maplibre-gl";

import { AFRICA_OUTLINE } from "./africaOutline";
import { MAP_LAND } from "./zoom";

const SOURCE = "africa-outline";

/**
 * Add the shape just above the basemap's background. Call once the style is loaded.
 * `onDrawn` is called when the shape is on screen, which is when a placeholder can go.
 */
export function addLandLayer(map: maplibregl.Map, onDrawn: () => void) {
  // the shape is prepared off the main thread; wait for it, then for the frame that draws it
  const whenLoaded = () => {
    if (!map.isSourceLoaded(SOURCE)) return;
    map.off("sourcedata", whenLoaded);
    map.once("render", onDrawn);
    map.triggerRepaint();
  };
  map.on("sourcedata", whenLoaded);
  map.addSource(SOURCE, {
    type: "geojson",
    data: {
      type: "Feature",
      properties: {},
      geometry: {
        type: "MultiPolygon",
        coordinates: AFRICA_OUTLINE.map((ring) => [ring]),
      },
    },
  });
  const layers = map.getStyle().layers;
  const aboveBackground = layers.find((l) => l.type !== "background")?.id;
  map.addLayer(
    {
      id: SOURCE,
      type: "fill",
      source: SOURCE,
      paint: { "fill-color": MAP_LAND },
    },
    aboveBackground,
  );
}
