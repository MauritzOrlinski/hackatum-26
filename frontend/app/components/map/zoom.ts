// Zoomed out, the map shows only the two heat maps. Single sites and water
// points appear from DETAIL_ZOOM on, while the heat maps fade into the background.

export const DETAIL_ZOOM = 8;
/** Single things are fully visible and the heat maps are gone. */
export const DETAIL_FULL_ZOOM = 10;
/** Detail data is fetched from this zoom on, a little before it becomes visible. */
export const DETAIL_LOAD_ZOOM = DETAIL_ZOOM - 1;

export const EMPTY: GeoJSON.FeatureCollection = {
  type: "FeatureCollection",
  features: [],
};

/** Africa with its islands, from Cabo Verde to Mauritius (west, south, east, north). */
export const AFRICA: [number, number, number, number] = [-26, -36, 60, 38.5];
/** Margin in pixels around Africa when the whole continent is shown. */
export const AFRICA_PADDING = 24;
/** Background and land colour of the dark basemap, for what is drawn before it arrives. */
export const MAP_BACKGROUND = "#0c0c0c";
export const MAP_LAND = "#16181d";
