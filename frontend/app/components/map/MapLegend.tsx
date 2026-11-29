import { useState } from "react";

import { Switch } from "~/components/ui/Field";
import { ChevronDownIcon } from "~/components/ui/icons";

import {
  FINANCIAL_COLOR,
  type HeatLayer,
  NATIONAL_MODES,
  NATIONAL_RAMP,
  type OutcomeMode,
  WATER_STATUS,
  heatColor,
  isNationalMode,
} from "./palette";

/**
 * The orange layer in each of its modes: tab label, title, the ends of its scale and,
 * for the national indicators, one line on what the number is.
 */
const OUTCOME: Record<
  OutcomeMode,
  { tab: string; title: string; ends: [string, string]; note?: string }
> = {
  change: {
    tab: "Change",
    title: "Improvement since 2016–20",
    ends: ["median", "most improved"],
  },
  wellbeing: {
    tab: "Economic wellbeing",
    title: "Economic wellbeing today",
    ends: ["median", "best off"],
  },
  literacy: {
    tab: "Literacy",
    title: "Adult literacy, by country",
    ends: ["0%", "100%"],
    note: "Adults who can read and write.",
  },
  under_five_mortality: {
    tab: "Child mortality",
    title: "Under-five mortality, by country",
    ends: ["150+ per 1,000", "0"],
    note: "Deaths before age five per 1,000 births.",
  },
  clean_cooking: {
    tab: "Clean cooking",
    title: "Clean cooking access, by country",
    ends: ["0%", "100%"],
    note: "People with clean cooking fuels.",
  },
  basic_sanitation: {
    tab: "Sanitation",
    title: "Basic sanitation, by country",
    ends: ["0%", "100%"],
    note: "People with a toilet not shared with other households.",
  },
};
const MODES: OutcomeMode[] = ["change", "wellbeing", ...NATIONAL_MODES];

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
              title={OUTCOME[outcomeMode].title}
              ends={OUTCOME[outcomeMode].ends}
              national={isNationalMode(outcomeMode)}
              checked={showOutcome}
              onChange={onShowOutcome}
            />
            {showOutcome && (
              <div
                role="group"
                aria-label="What the orange layer shows"
                className="mt-2 grid grid-cols-2 gap-0.5 rounded-lg border border-line p-0.5"
              >
                {MODES.map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={outcomeMode === mode}
                    onClick={() => onOutcomeMode(mode)}
                    className={`rounded-md px-1 py-1 font-medium transition-colors ${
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
            {showOutcome && OUTCOME[outcomeMode].note && (
              <p className="mt-2 text-subtle">
                {OUTCOME[outcomeMode].note} One value per country, latest within
                ten years; grey means none.
              </p>
            )}
          </div>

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
  layer,
  title,
  ends,
  national = false,
  checked,
  onChange,
}: {
  layer: HeatLayer;
  /** A national indicator: its own three-colour scale, not the heat colour. */
  national?: boolean;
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
              background: national
                ? `linear-gradient(to right, ${NATIONAL_RAMP.join(", ")})`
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
