// Thin client for the FastAPI backend (proxied under /api by Vite).

import type { FeatureCollection, MultiPolygon, Polygon } from "geojson";

export type Indicator =
  | "ndvi_dry"
  | "ntl"
  | "ndvi_dry_modis"
  | "dw_crops_dry"
  | "dw_built"
  | "buildings"
  | "rain";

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
  /** "year" for WPDx points: only the install year is known, the date is mid-year. */
  install_date_precision: "day" | "year";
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

export interface WaterPointDetail {
  wpdx_id: string;
  lat: number;
  lon: number;
  adm1: string | null;
  adm2: string | null;
  adm3: string | null;
  install_year: number | null;
  installer: string | null;
  source: string | null;
  report_date: string | null;
  status_id: string | null;
  status_clean: string | null;
  water_source_clean: string | null;
  water_tech_clean: string | null;
  management_clean: string | null;
  rehab_year: number | null;
  rehabilitator: string | null;
  is_urban: boolean | null;
  local_population: number | null;
  /** Rule-based guess, see backend pipeline/wpdx.py. */
  org_type: "government" | "ngo";
}

export const fetchWaterPoint = (wpdxId: string) =>
  get<WaterPointDetail>(`/water-points/${encodeURIComponent(wpdxId)}`);
