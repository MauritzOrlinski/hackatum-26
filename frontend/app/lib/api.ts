// Thin client for the FastAPI backend (proxied under /api by Vite).

import type { FeatureCollection, MultiPolygon, Polygon } from "geojson";

export type Indicator = "ndvi_dry" | "ntl";

export interface AoiProperties {
  id: string;
  name: string;
  kind: "site" | "control";
  parent_point_id: string;
  install_date: string | null;
  lon: number;
  lat: number;
}

export type AoiCollection = FeatureCollection<
  Polygon | MultiPolygon,
  AoiProperties
>;

export interface IndicatorValue {
  period_start: string;
  period_end: string;
  value: number | null;
  quality: number | null;
  source: string;
  meta: Record<string, unknown>;
}

export interface Timeseries {
  point_id: string;
  name: string;
  install_date: string | null;
  indicator: Indicator;
  site: { aoi_id: string; values: IndicatorValue[] } | null;
  control: { aoi_id: string; values: IndicatorValue[] } | null;
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`/api${path}`);
  if (!res.ok) {
    throw new Error(`${path} failed with ${res.status}. Is the backend running on port 8000?`);
  }
  return res.json();
}

export const fetchAois = () => get<AoiCollection>("/aois");

export const fetchTimeseries = (aoiId: string, indicator: Indicator) =>
  get<Timeseries>(`/aois/${encodeURIComponent(aoiId)}/timeseries?indicator=${indicator}`);
