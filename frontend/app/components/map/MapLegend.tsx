import { useState } from "react";

import { Switch } from "~/components/ui/Field";
import { ChevronDownIcon } from "~/components/ui/icons";

import {
  FINANCIAL_COLOR,
  type HeatLayer,
  type OutcomeMode,
  type OutcomeScale,
  WATER_STATUS,
  heatColor,
} from "./palette";

/** The orange layer in its two modes: tab label, title, and the ends of its scale on each scale. */
const OUTCOME: Record<
  OutcomeMode,
  { tab: string; title: string; ends: Record<OutcomeScale, [string, string]> }
> = {
  change: {
    tab: "Change",
    title: "Improvement since 2016–20",
    ends: {
      relative: ["median", "most improved"],
      absolute: ["none", "large"],
    },
  },
  wellbeing: {
    tab: "Economic wellbeing",
    title: "Economic wellbeing today",
    ends: { relative: ["median", "best off"], absolute: ["low", "high"] },
  },
};
const MODES: OutcomeMode[] = ["change", "wellbeing"];
/** Relative: a district's rank among all districts. Absolute: the size of the measure. */
const SCALES: [OutcomeScale, string][] = [
  ["relative", "Relative"],
  ["absolute", "Absolute"],
];

interface Props {
  showActivity: boolean;
  onShowActivity: (show: boolean) => void;
  showOutcome: boolean;
  onShowOutcome: (show: boolean) => void;
  outcomeMode: OutcomeMode;
  onOutcomeMode: (mode: OutcomeMode) => void;
  outcomeScale: OutcomeScale;
  onOutcomeScale: (scale: OutcomeScale) => void;
  showFinancial: boolean;
  onShowFinancial: (show: boolean) => void;
  showWaterPoints: boolean;
  onShowWaterPoints: (show: boolean) => void;
  ngoOnly: boolean;
  onNgoOnly: (only: boolean) => void;
  /** Single sites and water points are visible; show their key. */
  zoomedIn: boolean;
}

/** Card in the column at the top right: the layer switches and what the colours mean. */
export function MapLegend({
  showActivity,
  onShowActivity,
  showOutcome,
  onShowOutcome,
  outcomeMode,
  onOutcomeMode,
  outcomeScale,
  onOutcomeScale,
  showFinancial,
  onShowFinancial,
  showWaterPoints,
  onShowWaterPoints,
  ngoOnly,
  onNgoOnly,
  zoomedIn,
}: Props) {
  // folded at first on a phone, where it would cover a third of the map
  const [open, setOpen] = useState(
    () => window.matchMedia("(min-width: 640px)").matches,
  );
  return (
    <div className="theme-dark rounded-2xl border border-line bg-surface/95 text-xs shadow-float backdrop-blur">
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
              ends={OUTCOME[outcomeMode].ends[outcomeScale]}
              checked={showOutcome}
              onChange={onShowOutcome}
            />
            {showOutcome && (
              <>
                <Tabs
                  label="What the orange layer shows"
                  options={MODES.map((mode) => [mode, OUTCOME[mode].tab])}
                  value={outcomeMode}
                  onChange={onOutcomeMode}
                />
                <Tabs
                  label="How the orange layer is scaled"
                  options={SCALES}
                  value={outcomeScale}
                  onChange={onOutcomeScale}
                />
              </>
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
/** A row of buttons of which one is chosen. */
function Tabs<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  /** Read by screen readers. */
  label: string;
  options: [T, string][];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="mt-2 flex rounded-lg border border-line p-0.5"
    >
      {options.map(([id, text]) => (
        <button
          key={id}
          type="button"
          aria-pressed={value === id}
          onClick={() => onChange(id)}
          className={`flex-1 rounded-md py-1 font-medium transition-colors ${
            value === id ? "bg-ink text-surface" : "text-muted hover:text-ink"
          }`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

function HeatLayerRow({
  layer,
  title,
  ends,
  checked,
  onChange,
}: {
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
              background: `linear-gradient(to right, ${heatColor(layer, 0.1)}, ${heatColor(layer, 1)})`,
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
