// Thin client for the FastAPI backend (proxied under /api by Vite).

import type { FeatureCollection, MultiPolygon, Polygon } from "geojson";

export type Indicator =
  | "ndvi_dry"
  | "ntl"
  | "ndvi_dry_modis"
  | "dw_crops_dry"
  | "dw_built"
  | "buildings"
  | "rain"
  | "dw_trees"
  | "forest_loss_pct";

export type Sector = "water" | "forest" | "energy";
/** Sectors the map can show activity for; "other" has no measured outcome. */
export type MapSector = Sector | "other";

export interface AoiProperties {
  id: string;
  name: string;
  kind: "site" | "control";
  parent_point_id: string;
  install_date: string | null;
  lon: number;
  lat: number;
  sector: Sector;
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
    throw new Error(
      `${path} failed with ${res.status}. Is the backend running on port 8000?`,
    );
  }
  return res.json();
}

export const fetchAois = () => get<AoiCollection>("/aois");

export const fetchTimeseries = (aoiId: string, indicator: Indicator) =>
  get<Timeseries>(
    `/aois/${encodeURIComponent(aoiId)}/timeseries?indicator=${indicator}`,
  );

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

export interface RegionSummary {
  region: { id: string; country: string; name: string };
  indicators: Record<string, { year: number; value: number | null }[]>;
  organisations: {
    sector: string;
    organisation_id: string;
    name: string | null;
    org_type: string | null;
    activities: number;
    budget_usd: number | null;
    /** Sharing rule, not attribution: see the region_sector_org view in the backend. */
    share: number;
    share_method: "budget" | "equal";
  }[];
  located_interventions: Record<string, number>;
}

export const fetchRegionAt = (lon: number, lat: number) =>
  get<RegionSummary>(`/regions/at?lon=${lon}&lat=${lat}`);

export interface OrganisationRow {
  id: string;
  name: string;
  org_type: string | null;
  /** Activities and registry sites the organisation is named on, without water points. */
  activities: number;
  water_points: number;
  /** Sites with a comparison ring and computed indicators. */
  measured_sites: number;
  sectors: string[];
  countries: string[];
}

export interface OrganisationFilter {
  q?: string;
  sector?: string;
  country?: string;
  org_type?: string;
  measured?: boolean;
  limit?: number;
}

export const fetchOrganisations = (f: OrganisationFilter) => {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v) params.set(k, String(v));
  return get<{ total: number; organisations: OrganisationRow[] }>(
    `/organisations?${params}`,
  );
};

/** "reported" is a registry count; the other three are verdicts on an estimate. */
export type Evidence =
  "reported" | "evidence found" | "inconclusive" | "no evidence";

export interface SiteEstimate {
  site_id: string;
  name: string;
  start_year: number;
  value: number;
  low: number | null;
  high: number | null;
  years_before: number;
  years_after: number;
  evidence: Evidence;
}

export interface Estimate {
  sector: string;
  /** output: counted in a registry; peers: against other organisations' points nearby;
   *  site: against a comparison ring; district: against the country. */
  level: "output" | "peers" | "site" | "district";
  metric: string;
  value: number;
  unit: string;
  low: number | null;
  high: number | null;
  evidence: Evidence;
  basis: string;
  higher_is_better?: boolean;
  n?: number;
  n_total?: number;
  sites?: SiteEstimate[];
}

export interface OrganisationProfile {
  organisation: {
    id: string;
    name: string;
    org_type: string | null;
    source: string;
    same_name: { id: string; name: string }[];
  };
  summary: {
    activities: number;
    water_points: number;
    sectors: string[];
    countries: string[];
    districts: number;
    budget_usd: number | null;
    activities_with_budget: number;
    first_year: number | null;
    last_year: number | null;
  };
  estimates: Estimate[];
  projects: {
    source: string;
    source_id: string;
    title: string | null;
    sectors: string[];
    countries: string[];
    start_date: string | null;
    end_date: string | null;
    budget_usd: number | null;
    districts: number;
    roles: string;
    measured_site_id: string | null;
  }[];
  districts: {
    sector: string;
    region_id: string;
    name: string;
    country: string;
    activities: number;
    share: number;
    share_method: "budget" | "equal";
  }[];
}

// Organisation ids can contain slashes; the backend route takes the rest of the path.
export const fetchOrganisation = (id: string) =>
  get<OrganisationProfile>(
    `/organisations/${id.split("/").map(encodeURIComponent).join("/")}`,
  );
