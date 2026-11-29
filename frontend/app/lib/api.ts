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

const RETRIES = 3;
const RETRY_DELAY_MS = 800;

/**
 * GET a JSON resource. A failed connection or a 502-504 (the backend restarting) is
 * tried again a few times before giving up; any other error status fails at once.
 */
async function get<T>(path: string): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    const last = attempt === RETRIES;
    try {
      const res = await fetch(`/api${path}`);
      if (res.ok) return await res.json();
      if (last || ![502, 503, 504].includes(res.status)) {
        throw new HttpError(path, res.status);
      }
    } catch (error) {
      if (last || error instanceof HttpError) throw error;
    }
    await new Promise((resolve) => setTimeout(resolve, RETRY_DELAY_MS));
  }
}

class HttpError extends Error {
  constructor(path: string, status: number) {
    super(`${path} failed with ${status}. Is the backend running?`);
  }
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

export interface LiteracyContext {
  scope: "national";
  source: string;
  updated: string;
  series: { year: number; value: number }[];
  latest: { year: number; value: number } | null;
  eligible: boolean;
  status: "included" | "stale" | "missing";
  max_age: number;
  weight: number;
  change_pp: number | null;
}

export interface NationalContext extends Omit<LiteracyContext, "change_pp"> {
  change: number | null;
}

export interface RegionSummary {
  under_five_mortality?: NationalContext;
  clean_cooking?: NationalContext;
  basic_sanitation?: NationalContext;
  literacy?: LiteracyContext;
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
    source_url?: string | null;
    location_note?: string | null;
    date_note?: string | null;
    evidence_kind?: string | null;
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

/** Walking time to the nearest health facility at one site, estimated three ways. */
export interface HealthAccess {
  /** Facilities known within the search radius around the site. */
  n_facilities: number;
  /** Travel-time model (Malaria Atlas Project, 2019), minutes on foot and motorised. */
  grid_walk_min: number | null;
  grid_motor_min: number | null;
  /** Quickest route on today's OpenStreetMap roads and paths, minutes on foot. */
  shortest_walk_min: number | null;
  /** Share of random walks from the site that reach a facility, and their mean minutes. */
  walk_probability: number | null;
  walk_min: number | null;
  /** False when the site is too far from any mapped road or path. */
  on_network: boolean;
}

export const fetchSiteAccess = (pointId: string) =>
  get<{ health: HealthAccess | null }>(
    `/sites/${encodeURIComponent(pointId)}/access`,
  );

/** One NGO in the market list. */
export interface MarketRow {
  id: string;
  name: string;
  /** A (safest) to E, from the scorecard. */
  rating: string;
  /** Yearly loan rate from our data alone, in per cent. */
  model_rate_pct: number;
  /** Our rate corrected by the quotes. */
  market_rate_pct: number;
  n_quotes: number;
  /** Scorecard points, 0 to 100. */
  score: number;
  /** Activities, sites and water points on record. */
  activities: number;
  districts_measured: number;
  districts_improved: number;
}

/** The orders of the market list; see market.SORTS in the backend. */
export type MarketSort =
  "rate" | "rating" | "activity" | "quotes" | "impact" | "name";

export interface ScoreFactor {
  factor: string;
  value: string;
  points: number;
  max_points: number;
}

/** One NGO as a borrower: how the rate is built and what has been quoted. */
export interface MarketBook extends MarketRow {
  model: {
    score: number;
    rating: string;
    probability_of_default: number;
    risk_free_pct: number;
    risk_premium_pct: number;
    expected_loss_pct: number;
    rate_pct: number;
    factors: ScoreFactor[];
  };
  market: {
    rate_pct: number;
    n_quotes: number;
    median_quote_pct: number | null;
    low_pct: number | null;
    high_pct: number | null;
    implied_default_probability: number;
  };
  /** Newest first. */
  quotes: { rate_pct: number; at: string }[];
  assumptions: {
    risk_free_pct: number;
    loss_given_default: number;
    /** Our rate counts like this many quotes. */
    model_weight: number;
  };
}

/** One page of the market list: `limit` NGOs from position `offset` on. */
export const fetchMarket = (
  q: string,
  sort: MarketSort,
  limit: number,
  offset = 0,
) =>
  get<{ total: number; ngos: MarketRow[] }>(
    `/market?${new URLSearchParams({ q, sort, limit: String(limit), offset: String(offset) })}`,
  );

export const fetchBook = (id: string) =>
  get<MarketBook>(`/market/${encodeURIComponent(id)}/book`);

/**
 * Send a change to the backend and return its JSON answer. The session cookie travels
 * along by itself. Fails with the backend's own message where it gives one.
 */
async function send<T>(
  method: string,
  path: string,
  body?: unknown,
): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    throw new Error(
      typeof detail === "string" ? detail : `Failed (${res.status}).`,
    );
  }
  return res.json();
}

/**
 * Buy a position, or replace the one held: the yearly rate at which you would lend, the
 * amount in euros and the confidence from 0 to 1. Needs an account. Returns the updated book.
 */
export const buyPosition = (
  id: string,
  ratePct: number,
  amountEur: number,
  confidence: number,
) =>
  send<MarketBook>("POST", `/market/${encodeURIComponent(id)}/quotes`, {
    rate_pct: ratePct,
    amount_eur: amountEur,
    confidence,
  });

/** How many of an NGO's measured places (districts, and sites with a clear result) improved. */
export interface ImpactCount {
  measured: number;
  improved: number;
  verdict: Evidence | null;
}

/** One organisation in one district, from its first located activity there. */
export interface Engagement {
  district: string;
  country: string;
  start_year: number | null;
  activities: number;
  budget_usd: number | null;
  /** Its part of the district among all organisations recorded there, 0 to 1. */
  share: number;
  share_method: "budget" | "activities";
  other_orgs: number;
  /** Against districts without any organisation; null when not measurable. */
  result: "improved" | "no effect" | "worsened" | null;
}

/** Whether the districts an organisation worked in improved, and its share of them. */
export interface Contribution {
  districts: number;
  measured: number;
  improved: number;
  no_effect: number;
  worsened: number;
  budget_usd: number | null;
  /** Sum of its shares in improved districts. */
  owned_improved: number;
  median_other_orgs: number;
  verdict: Evidence;
  /** Analysed sites: night lights at the place against the ring around it. */
  sites: number;
  sites_improved: number;
  sites_worsened: number;
  site_results: {
    point_id: string;
    name: string | null;
    start_year: number;
    /** Change in night lights at the site minus that in its ring. */
    change: number;
    /** Among all analysed sites: the best fifth improved, the worst fifth worsened. */
    result: "improved" | "no effect" | "worsened";
  }[];
  /** How often a district without any organisation counts as improved. */
  base_rate: number;
  /** Largest budget first, at most 50. */
  engagements: Engagement[];
}

/** Null for an organisation without a located activity. */
export const fetchContribution = (id: string) =>
  get<{ contribution: Contribution | null }>(
    `/market/${encodeURIComponent(id)}/contribution`,
  ).then((r) => r.contribution);

/** A position in the portfolio: money the account would lend to an NGO at its own rate. */
export interface Holding extends MarketRow {
  my_rate_pct: number;
  /** Null for a quote from before positions had an amount. */
  amount_eur: number | null;
  /** 0 to 1. */
  confidence: number | null;
  since: string;
  impact: ImpactCount;
}

/** An NGO the account follows, with the market rate on the day it started. */
export interface Tracker extends MarketRow {
  rate_at_start_pct: number;
  since: string;
  impact: ImpactCount;
}

/** The signed-in account and everything computed from its choices. */
export interface Account {
  account: { name: string };
  portfolio: Holding[];
  trackers: Tracker[];
  impact: {
    /** Per cent of districts improved where the portfolio's NGOs worked, weighted by money. */
    score: number | null;
    /** The score of picking blindly. */
    base_score: number;
    improved: number;
    measured: number;
    measured_ngos: number;
    ngos: number;
  };
  mean_my_rate_pct: number | null;
  mean_market_rate_pct: number | null;
  /** What one account can have invested at a time, and what it has. */
  budget_eur: number;
  invested_eur: number;
}

/** Null when nobody is signed in. */
export const fetchAccount = () =>
  get<Account | { account: null }>("/account").then((a) =>
    a.account ? (a as Account) : null,
  );

export const signIn = (
  mode: "login" | "register",
  name: string,
  password: string,
) => send<Account>("POST", `/account/${mode}`, { name, password });

export const signOut = () => send<unknown>("POST", "/account/logout");

/** Erase the account with its positions and trackers. */
export const deleteAccount = () => send<unknown>("DELETE", "/account");

export const setTracked = (id: string, tracked: boolean) =>
  send<Account>(
    tracked ? "PUT" : "DELETE",
    `/account/trackers/${encodeURIComponent(id)}`,
  );

/** Cancel the position in an NGO; its quote leaves the market rate. */
export const withdrawQuote = (id: string) =>
  send<Account>("DELETE", `/account/portfolio/${encodeURIComponent(id)}`);

/** What the user enters for a repayment check; an empty field is "not known". */
export interface RepaymentInput {
  loan_amount: number;
  years: number;
  annual_income: number | null;
  operating_costs: number | null;
  available_cash: number | null;
  existing_debt_service: number | null;
}

/** Result of stress-testing a loan to an NGO at its market rate. */
export interface RepaymentCheck {
  status: "assessed" | "insufficient_financial_data" | "no_cash_flow_capacity";
  loan_rate_pct: number;
  missing_information: string[];
  /** Income minus operating costs: what is left to serve debt. */
  cash_flow_for_debt: number | null;
  /** Lowest yearly ratio of that cash flow to the debt payments; 1.25 is the usual minimum. */
  dscr_min: number | null;
  max_affordable_loan: number | null;
  /** Share of stress scenarios in which the loan is repaid on time, and its sensitivity range. */
  repaid_share: number | null;
  repaid_share_range: [number, number] | null;
  risk_category: string;
  risk_factors: string[];
  scenarios: number | null;
  /** The scenario failures as a default rate per year, and the loan rate that goes with it. */
  yearly_default_rate: number | null;
  rate_at_that_risk_pct: number | null;
}

export const postRepaymentCheck = (id: string, input: RepaymentInput) =>
  send<RepaymentCheck>(
    "POST",
    `/market/${encodeURIComponent(id)}/repayment`,
    input,
  );

/** A map window as west, south, east, north. */
export type MapWindow = [number, number, number, number];

/** An NGO with located activity inside a map window. */
export interface TopNgo {
  id: string;
  name: string;
  /** Activities, sites and water points on record in the window. */
  activities: number;
  /** How many of those are water points. */
  water_points: number;
}

export const fetchTopNgos = (view: MapWindow, sectors: MapSector[]) =>
  get<{ ngos: TopNgo[] }>(
    `/top-ngos?${new URLSearchParams({ bbox: view.join(","), sectors: sectors.join(",") })}`,
  );
