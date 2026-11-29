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
      // of the relative scale; see OUTCOME_RAMP for both
      [0, 0],
      [0.5, 0],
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

/** What the orange layer shows: improvement over time, or how well off a district is today. */
export type OutcomeMode = "change" | "wellbeing";

/**
 * How the orange layer is scaled: by a district's rank among all districts, or by the size
 * of the measure itself on a logarithmic scale.
 */
export type OutcomeScale = "relative" | "absolute";

/**
 * Opacity by heat density for the orange layer. A rank is only shown above the median; an
 * absolute strength starts at nothing, so it is shown from the bottom.
 */
export const OUTCOME_RAMP: Record<OutcomeScale, [number, number][]> = {
  relative: [
    [0, 0],
    [0.5, 0], // improved less than the median African district: not shown
    [0.75, 0.55],
    [1, 0.95],
  ],
  absolute: [
    // even steps, so that weak and strong stay apart
    [0, 0],
    [0.1, 0.12],
    [0.5, 0.5],
    [1, 0.95],
  ],
};

/** Water points by whether water was available at the last visit. */
export const WATER_STATUS = [
  { id: "Yes", label: "Water available", color: "#00b894" },
  { id: "No", label: "No water", color: "#ec4647" },
  { id: "Unknown", label: "Status unknown", color: "#8a8a8a" },
] as const;

/** Banks, ATMs and money agents. */
export const FINANCIAL_COLOR = "#ffd23f";
