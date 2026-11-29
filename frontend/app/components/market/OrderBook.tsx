import type { MarketBook } from "~/lib/api";
import { formatRate } from "~/lib/format";
import { CONTROL_COLOR, INK, LINE, MUTED, SITE_COLOR } from "~/lib/theme";

const WIDTH = 560;
const HEIGHT = 96;
const PAD = 16;
const AXIS_Y = 58;
const MAX_LISTED = 8;
/** Room a marker's label needs, in the chart's own units. */
const LABEL_WIDTH = 44;
/** How far a marker steps aside when the other one is at the same rate. */
const SIDE_STEP = 2;

/** The quotes on a rate axis, with our rate and the market rate marked. */
export function OrderBook({ book }: { book: MarketBook }) {
  const rates = book.quotes.map((q) => q.rate_pct);
  const all = [...rates, book.model_rate_pct, book.market_rate_pct];
  const low = Math.max(0, Math.floor(Math.min(...all) - 1));
  const high = Math.ceil(Math.max(...all) + 1);
  const x = (rate: number) =>
    PAD + ((rate - low) / (high - low)) * (WIDTH - 2 * PAD);
  const ticks = [low, (low + high) / 2, high];
  // Without quotes the two rates are the same, and with few they are close: the two markers
  // then stand side by side instead of on top of each other.
  const close =
    Math.abs(x(book.model_rate_pct) - x(book.market_rate_pct)) < LABEL_WIDTH;
  const oursLeft = book.model_rate_pct <= book.market_rate_pct;

  return (
    <div>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="w-full"
        role="img"
        aria-label={`${rates.length} quotes between ${formatRate(low)} and ${formatRate(high)}; our rate ${formatRate(book.model_rate_pct)}, market rate ${formatRate(book.market_rate_pct)}`}
      >
        <line x1={PAD} x2={WIDTH - PAD} y1={AXIS_Y} y2={AXIS_Y} stroke={LINE} />
        {ticks.map((t) => (
          <text
            key={t}
            x={x(t)}
            y={AXIS_Y + 18}
            textAnchor="middle"
            fontSize="11"
            fill={MUTED}
          >
            {formatRate(t)}
          </text>
        ))}
        {/* one dot per quote; equal quotes pile up */}
        {rates.map((rate, i) => {
          const before = rates.slice(0, i).filter((r) => r === rate).length;
          return (
            <circle
              key={i}
              cx={x(rate)}
              cy={AXIS_Y - 8 - before * 9}
              r={4}
              fill={INK}
              fillOpacity={0.55}
            />
          );
        })}
        <Marker
          x={x(book.model_rate_pct)}
          color={CONTROL_COLOR}
          label="Ours"
          side={close ? (oursLeft ? "left" : "right") : "middle"}
        />
        <Marker
          x={x(book.market_rate_pct)}
          color={SITE_COLOR}
          label="Market"
          side={close ? (oursLeft ? "right" : "left") : "middle"}
        />
      </svg>

      {book.quotes.length === 0 ? (
        <p className="text-sm text-muted">
          No quotes yet. The market rate is our rate until someone quotes.
        </p>
      ) : (
        <ul className="mt-2 divide-y divide-line text-sm">
          {book.quotes.slice(0, MAX_LISTED).map((quote, i) => (
            <li key={i} className="flex justify-between py-1.5">
              <span className="font-medium tabular-nums">
                {formatRate(quote.rate_pct)}
              </span>
              <span className="text-subtle">
                {quote.at.replace("T", " ").slice(0, 16)}
              </span>
            </li>
          ))}
          {book.quotes.length > MAX_LISTED && (
            <li className="py-1.5 text-xs text-subtle">
              and {book.quotes.length - MAX_LISTED} earlier
            </li>
          )}
        </ul>
      )}
    </div>
  );
}

function Marker({
  x,
  color,
  label,
  side,
}: {
  x: number;
  color: string;
  label: string;
  /** "middle": alone, label centred. "left"/"right": next to the other marker. */
  side: "left" | "middle" | "right";
}) {
  const step = side === "left" ? -SIDE_STEP : side === "right" ? SIDE_STEP : 0;
  const anchor =
    side === "left" ? "end" : side === "right" ? "start" : "middle";
  return (
    <g transform={`translate(${step} 0)`}>
      <line
        x1={x}
        x2={x}
        y1={14}
        y2={AXIS_Y + 4}
        stroke={color}
        strokeWidth={2}
      />
      <text
        x={x}
        y={10}
        textAnchor={anchor}
        fontSize="11"
        fontWeight="600"
        fill={color}
      >
        {label}
      </text>
    </g>
  );
}
