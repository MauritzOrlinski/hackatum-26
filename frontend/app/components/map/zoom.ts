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
