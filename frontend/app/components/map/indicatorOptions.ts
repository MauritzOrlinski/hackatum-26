/** Indicators used by the improvement and wellbeing heat maps. */
export const INDICATOR_OPTIONS = [
  { id: "water", label: "Water availability", text: "Improvement · share of points with water" },
  { id: "forest", label: "Forest loss", text: "Improvement · reduction in yearly forest loss" },
  { id: "energy", label: "Night lights", text: "Improvement and wellbeing · economic activity" },
  { id: "health_access", label: "Health care access", text: "Wellbeing · walking time to health care" },
  { id: "relative_wealth", label: "Relative wealth", text: "Wellbeing · wealth within each country" },
  { id: "literacy", label: "Adult literacy", text: "Both modes · national indicator" },
  { id: "under_five_mortality", label: "Under-five mortality", text: "Both modes · national indicator" },
  { id: "clean_cooking", label: "Clean cooking access", text: "Both modes · national indicator" },
  { id: "basic_sanitation", label: "Basic sanitation", text: "Both modes · national indicator" },
] as const;

export type HeatIndicator = (typeof INDICATOR_OPTIONS)[number]["id"];
export const ALL_HEAT_INDICATORS = INDICATOR_OPTIONS.map((option) => option.id);
