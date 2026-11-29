// Colours and names of what the map draws. Kept apart from the layer code so that the
// legend and the panels can use them without loading the map library.

export type HeatLayer = "activity" | "outcome";

interface HeatStyle {
  /** r, g, b of the single hue; strength is shown by opacity only, so the two mix cleanly. */
  rgb: [number, number, number];
  /** Opacity by heat density (0-1). */
  ramp: [number, number][];
  /** Blur radius in pixels at zoom 0; doubles with every zoom level, like the grid spacing. */
  radiusAtZoom0: number;
  intensity: number;
}

export const HEAT_STYLE: Record<HeatLayer, HeatStyle> = {
  activity: {
    rgb: [50, 140, 255],
    ramp: [
      [0, 0],
      [0.1, 0.18],
      [0.5, 0.5],
      [1, 0.75], // never opaque, so the outcome underneath shows through
    ],
    radiusAtZoom0: 0.4, // grid spacing 0.1 degrees = 0.14 px at zoom 0
    intensity: 0.45,
  },
  outcome: {
    rgb: [255, 122, 0],
    ramp: [
      [0, 0],
      [0.5, 0], // improved less than the median African district: not shown
      [0.75, 0.55],
      [1, 0.95],
    ],
    // Grid spacing 0.3 degrees = 0.43 px at zoom 0. The blur is over three cells wide:
    // outcomes are per district, and this melts the district edges.
    radiusAtZoom0: 1.4,
    intensity: 0.34,
  },
};

/** CSS colour of a layer at a given strength, for the legend. */
export function heatColor(layer: HeatLayer, alpha: number): string {
  return `rgba(${HEAT_STYLE[layer].rgb.join(", ")}, ${alpha})`;
}

/** Indicators that exist per country only and are drawn as filled countries, not as heat. */
export const NATIONAL_MODES = [
  "literacy",
  "under_five_mortality",
  "clean_cooking",
  "basic_sanitation",
] as const;
export type NationalMode = (typeof NATIONAL_MODES)[number];

/**
 * What the orange layer shows: improvement over time, how well off a district is today,
 * or one of the national indicators.
 */
export type OutcomeMode = "change" | "wellbeing" | NationalMode;

export const isNationalMode = (mode: OutcomeMode): mode is NationalMode =>
  (NATIONAL_MODES as readonly string[]).includes(mode);

/** Colours of the national indicators, from the worse to the better end of the scale. */
export const NATIONAL_RAMP = ["#fff0cc", "#ffad4a", "#b94300"] as const;
export const NATIONAL_NO_DATA = "#59616b";

/** Water points by whether water was available at the last visit. */
export const WATER_STATUS = [
  { id: "Yes", label: "Water available", color: "#00b894" },
  { id: "No", label: "No water", color: "#ec4647" },
  { id: "Unknown", label: "Status unknown", color: "#8a8a8a" },
] as const;

/** Banks, ATMs and money agents. */
export const FINANCIAL_COLOR = "#ffd23f";
