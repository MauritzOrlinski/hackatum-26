import { useState } from "react";

import { Switch } from "~/components/ui/Field";
import { ChevronDownIcon } from "~/components/ui/icons";

import { FINANCIAL_COLOR } from "./financialLayer";
import { type HeatLayer, type OutcomeMode, heatColor, isNationalMode } from "./heatLayers";
import { WATER_STATUS } from "./waterPointLayer";

/** The orange layer in its two modes: tab label, title, and the ends of its scale. */
const OUTCOME: Record<
  OutcomeMode,
  { tab: string; title: string; ends: [string, string] }
> = {
  change: {
    tab: "Change",
    title: "Improvement since 2016–20",
    ends: ["median", "most improved"],
  },
  literacy: {
    tab: "Literacy",
    title: "National adult literacy",
    ends: ["0%", "100%"],
  },
  under_five_mortality: {
    tab: "Child mortality", title: "National under-five mortality", ends: ["150+ / 1,000", "0 / 1,000"],
  },
  clean_cooking: {
    tab: "Clean cooking", title: "National clean cooking access", ends: ["0%", "100%"],
  },
  basic_sanitation: {
    tab: "Sanitation", title: "National basic sanitation", ends: ["0%", "100%"],
  },
  wellbeing: {
    tab: "Wellbeing",
    title: "Wellbeing & opportunity",
    ends: ["median", "best off"],
  },
};
const MODES: OutcomeMode[] = ["change", "wellbeing", "literacy", "under_five_mortality", "clean_cooking", "basic_sanitation"];

interface Props {
  showActivity: boolean;
  onShowActivity: (show: boolean) => void;
  showOutcome: boolean;
  onShowOutcome: (show: boolean) => void;
  outcomeMode: OutcomeMode;
  onOutcomeMode: (mode: OutcomeMode) => void;
  showFinancial: boolean;
  onShowFinancial: (show: boolean) => void;
  showWaterPoints: boolean;
  onShowWaterPoints: (show: boolean) => void;
  ngoOnly: boolean;
  onNgoOnly: (only: boolean) => void;
  /** Single sites and water points are visible; show their key. */
  zoomedIn: boolean;
}

/** Floating card at the top right: the layer switches and what the colours mean. */
export function MapLegend({
  showActivity,
  onShowActivity,
  showOutcome,
  onShowOutcome,
  outcomeMode,
  onOutcomeMode,
  showFinancial,
  onShowFinancial,
  showWaterPoints,
  onShowWaterPoints,
  ngoOnly,
  onNgoOnly,
  zoomedIn,
}: Props) {
  const [open, setOpen] = useState(true);
  return (
    <div className="theme-dark absolute right-3 top-3 z-10 w-60 rounded-2xl border border-line bg-surface/95 text-xs shadow-float backdrop-blur">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex w-full items-center justify-between px-4 py-3 font-medium"
      >
        Layers
        <span className={`text-muted ${open ? "rotate-180" : ""}`}>
          <ChevronDownIcon />
        </span>
      </button>

      {open && (
        <div className="space-y-3.5 px-4 pb-4">
          <HeatLayerRow
            layer="activity"
            title="NGO activity"
            ends={["less", "more"]}
            checked={showActivity}
            onChange={onShowActivity}
          />
          <div>
            <HeatLayerRow
              layer="outcome"
              literacy={isNationalMode(outcomeMode)}
              title={OUTCOME[outcomeMode].title}
              ends={OUTCOME[outcomeMode].ends}
              checked={showOutcome}
              onChange={onShowOutcome}
            />
            {showOutcome && (
              <div
                role="group"
                aria-label="What the orange layer shows"
                className="mt-2 grid grid-cols-2 gap-1 rounded-lg border border-line p-0.5"
              >
                {MODES.map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={outcomeMode === mode}
                    onClick={() => {
                      onOutcomeMode(mode);
                      if (isNationalMode(mode)) onShowActivity(false);
                    }}
                    className={`flex-1 rounded-md py-1 font-medium transition-colors ${
                      outcomeMode === mode
                        ? "bg-ink text-surface"
                        : "text-muted hover:text-ink"
                    }`}
                  >
                    {OUTCOME[mode].tab}
                  </button>
                ))}
              </div>
            )}
          </div>

          {showOutcome && outcomeMode === "literacy" && (
            <p className="text-subtle">
              Adults aged 15+ who can read and write. Latest national observation
              within ten years; years differ by country. Grey means missing or stale
              data. Click a district for its year and history.
            </p>
          )}
          {showOutcome && (outcomeMode === "under_five_mortality" || outcomeMode === "clean_cooking" || outcomeMode === "basic_sanitation") && (
            <p className="text-subtle">
              {outcomeMode === "under_five_mortality"
                ? "Deaths before age five per 1,000 live births. Lower is better; values above 150 share the lightest colour."
                : outcomeMode === "basic_sanitation"
                  ? "Population using improved sanitation facilities not shared with other households. Higher is better."
                  : "Population with access to clean cooking fuels and technologies. Higher is better."}
              {" "}National estimates within ten years; grey means missing or stale data.
              Click a district for the year and history.
            </p>
          )}
          {showOutcome && outcomeMode === "wellbeing" && (
            <p className="text-subtle">
              Night lights, healthcare access, and relative wealth. Literacy, child mortality,
              clean cooking, and sanitation are shown separately and do not affect this score.
              Relative ranking, not an absolute score.
            </p>
          )}

          {zoomedIn && (
            <div className="space-y-2.5 border-t border-line pt-3.5">
              <KeyRow swatch="h-3 w-3 rounded-full border-2 border-site bg-site/30">
                Analysed site
              </KeyRow>
              <KeyRow swatch="h-3 w-3 rounded-full border-2 border-dashed border-control">
                Comparison ring
              </KeyRow>
              <Switch checked={showFinancial} onChange={onShowFinancial}>
                <span className="flex items-center gap-2 text-xs">
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ backgroundColor: FINANCIAL_COLOR }}
                  />
                  Banks and money agents
                </span>
              </Switch>
              <Switch checked={showWaterPoints} onChange={onShowWaterPoints}>
                <span className="text-xs">Water points</span>
              </Switch>
              {showWaterPoints && (
                <>
                  <ul className="space-y-1 pl-0.5 text-muted">
                    {WATER_STATUS.map((s) => (
                      <li key={s.id} className="flex items-center gap-2">
                        <span
                          className="h-2 w-2 rounded-full"
                          style={{ backgroundColor: s.color }}
                        />
                        {s.label}
                      </li>
                    ))}
                  </ul>
                  <Switch
                    checked={ngoOnly}
                    onChange={onNgoOnly}
                    hint="Hides points built by government bodies, or reported by a ministry with no named builder"
                  >
                    <span className="text-xs">Hide government points</span>
                  </Switch>
                </>
              )}
            </div>
          )}

          <p className="border-t border-line pt-3 text-subtle">
            Overlap is not proof of impact.
          </p>
        </div>
      )}
    </div>
  );
}

/** Switch for one heat map, with its colour scale underneath. */
function HeatLayerRow({
  literacy = false,
  layer,
  title,
  ends,
  checked,
  onChange,
}: {
  literacy?: boolean;
  layer: HeatLayer;
  title: string;
  /** Labels under the left and right end of the scale. */
  ends: [string, string];
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div>
      <Switch checked={checked} onChange={onChange}>
        <span className="text-xs font-medium">{title}</span>
      </Switch>
      {checked && (
        <>
          <div
            className="mt-2 h-1.5 rounded-full"
            style={{
              background: literacy
                ? "linear-gradient(to right, #fff0cc, #ffad4a, #b94300)"
                : `linear-gradient(to right, ${heatColor(layer, 0.1)}, ${heatColor(layer, 1)})`,
            }}
          />
          <div className="mt-1 flex justify-between text-subtle">
            <span>{ends[0]}</span>
            <span>{ends[1]}</span>
          </div>
        </>
      )}
    </div>
  );
}

function KeyRow({
  swatch,
  children,
}: {
  /** Classes that draw the symbol. */
  swatch: string;
  children: React.ReactNode;
}) {
  return (
    <p className="flex items-center gap-2.5">
      <span className={`shrink-0 ${swatch}`} />
      {children}
    </p>
  );
}
