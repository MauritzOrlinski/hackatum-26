// Which indicator charts a site shows, and how each is labelled.

import type { Indicator, Sector } from "~/lib/api";

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];
const monthYear = (iso: string) =>
  `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;

export type Period = "season" | "year" | "month";

export const PERIOD_LABEL: Record<
  Period,
  (start: string, end: string) => string
> = {
  season: (s, e) => `Dry season ${monthYear(s)} – ${monthYear(e)}`,
  year: (s) => s.slice(0, 4),
  month: (s) => monthYear(s),
};

export const GROUPS = [
  "Forest",
  "Vegetation",
  "Settlement",
  "Context",
] as const;

export interface ChartSpec {
  indicator: Indicator;
  group: (typeof GROUPS)[number];
  title: string;
  note: string;
  unit: string;
  decimals: number;
  period: Period;
  /** Sectors whose sites show this chart; charts are only fetched for these. */
  sectors: Sector[];
}

/** One chart per indicator, in display order. Each has its own y-axis. */
const CHARTS: ChartSpec[] = [
  {
    indicator: "forest_loss_pct",
    group: "Forest",
    title: "Forest loss",
    note: "Share of the area's year-2000 forest lost in each year, in % (Hansen, 30 m). Lower is better.",
    unit: "%",
    decimals: 2,
    period: "year",
    sectors: ["forest"],
  },
  {
    indicator: "dw_trees",
    group: "Forest",
    title: "Tree cover share",
    note: "Mean probability that a pixel is tree-covered, per year (Dynamic World, 10 m). Shows regrowth.",
    unit: "",
    decimals: 3,
    period: "year",
    sectors: ["forest"],
  },
  {
    indicator: "ndvi_dry",
    group: "Vegetation",
    title: "Dry-season NDVI, Sentinel-2",
    note: "Median NDVI per dry season at 10 m. Higher means greener. Slow to compute.",
    unit: "",
    decimals: 2,
    period: "season",
    sectors: ["water"],
  },
  {
    indicator: "ndvi_dry_modis",
    group: "Vegetation",
    title: "Dry-season NDVI, MODIS",
    note: "Same idea at 250 m: coarser, but cheap and with a longer history.",
    unit: "",
    decimals: 2,
    period: "season",
    sectors: ["water"],
  },
  {
    indicator: "dw_crops_dry",
    group: "Vegetation",
    title: "Cropland share in the dry season",
    note: "Mean probability that a pixel is cropland (Dynamic World, 10 m).",
    unit: "",
    decimals: 3,
    period: "season",
    sectors: ["water"],
  },
  {
    indicator: "buildings",
    group: "Settlement",
    title: "Building density",
    note: "Buildings per km² per year (Open Buildings Temporal). Data ends 2023.",
    unit: "per km²",
    decimals: 0,
    period: "year",
    sectors: ["water"],
  },
  {
    indicator: "dw_built",
    group: "Settlement",
    title: "Built-up share",
    note: "Mean probability that a pixel is built-up, per year (Dynamic World, 10 m).",
    unit: "",
    decimals: 3,
    period: "year",
    sectors: ["water"],
  },
  {
    indicator: "ntl",
    group: "Settlement",
    title: "Night lights",
    note: "Mean radiance per month (nW/cm²/sr), VIIRS, about 500 m.",
    unit: "nW/cm²/sr",
    decimals: 2,
    period: "month",
    sectors: ["water", "energy"],
  },
  {
    indicator: "rain",
    group: "Context",
    title: "Rainfall",
    note: "Total per year in mm (CHIRPS, 5.5 km). A wet year greens site and control alike.",
    unit: "mm",
    decimals: 0,
    period: "year",
    sectors: ["water"],
  },
];

/** The charts shown for a site of this sector, in display order. */
export const chartsFor = (sector: Sector) =>
  CHARTS.filter((c) => c.sectors.includes(sector));
