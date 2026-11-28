import { formatSigned } from "~/lib/format";
import { INK, LINE, MUTED, SURFACE } from "~/lib/theme";

const WIDTH = 176;
const HEIGHT = 34;
const PAD = 10;
const MID = 14; // y of the axis

interface Props {
  value: number;
  low: number | null;
  high: number | null;
  higherIsBetter: boolean;
}

/**
 * An estimate and its 95 % interval on an axis centred on zero, so it is
 * visible at a glance whether the interval crosses "no change". The better
 * side is labelled in words; the verdict next to it carries the conclusion.
 */
export function IntervalBar({ value, low, high, higherIsBetter }: Props) {
  const extent =
    Math.max(Math.abs(value), Math.abs(low ?? 0), Math.abs(high ?? 0)) * 1.15 ||
    1;
  const x = (v: number) =>
    PAD + ((v + extent) / (2 * extent)) * (WIDTH - 2 * PAD);
  const hasInterval = low !== null && high !== null;
  const description = hasInterval
    ? `${formatSigned(value)}, 95 % interval ${formatSigned(low)} to ${formatSigned(high)}`
    : `${formatSigned(value)}, no interval`;

  return (
    <svg
      width={WIDTH}
      height={HEIGHT}
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      role="img"
      aria-label={description}
      className="shrink-0"
    >
      <title>{description}</title>
      <line x1={PAD} x2={WIDTH - PAD} y1={MID} y2={MID} stroke={LINE} />
      <line x1={x(0)} x2={x(0)} y1={MID - 8} y2={MID + 8} stroke={MUTED} />
      {hasInterval && (
        <line
          x1={x(low)}
          x2={x(high)}
          y1={MID}
          y2={MID}
          stroke={INK}
          strokeWidth={2}
          strokeLinecap="round"
        />
      )}
      <circle
        cx={x(value)}
        cy={MID}
        r={4.5}
        fill={INK}
        stroke={SURFACE}
        strokeWidth={2}
      />
      <text
        x={x(0)}
        y={HEIGHT - 1}
        textAnchor="middle"
        fontSize={9}
        fill={MUTED}
      >
        0
      </text>
      <text
        x={higherIsBetter ? WIDTH - PAD : PAD}
        y={HEIGHT - 1}
        textAnchor={higherIsBetter ? "end" : "start"}
        fontSize={9}
        fill={MUTED}
      >
        {higherIsBetter ? "better →" : "← better"}
      </text>
    </svg>
  );
}
