import { Table, Td, Th } from "~/components/ui/Table";
import type { MarketBook } from "~/lib/api";
import { formatPercent, formatRate } from "~/lib/format";

/** How our rate is built: the three terms, and the scorecard behind the rating. */
export function RateBreakdown({ book }: { book: MarketBook }) {
  const { model, assumptions } = book;
  const terms: [string, string, string][] = [
    ["Risk-free rate", formatRate(model.risk_free_pct), "assumed"],
    [
      `Risk premium for rating ${model.rating}`,
      formatRate(model.risk_premium_pct),
      "assumed",
    ],
    [
      "Expected loss",
      formatRate(model.expected_loss_pct),
      `${(model.probability_of_default * 100).toFixed(1)}% default a year × ${formatPercent(assumptions.loss_given_default)} lost`,
    ],
  ];
  return (
    <div>
      <dl className="px-5 py-3 text-sm">
        {terms.map(([label, value, note]) => (
          <div key={label} className="flex items-baseline gap-3 py-1.5">
            <dt className="flex-1 text-muted">{label}</dt>
            <dd className="text-xs text-subtle">{note}</dd>
            <dd className="w-16 text-right font-medium tabular-nums">
              {value}
            </dd>
          </div>
        ))}
        <div className="mt-1 flex items-baseline gap-3 border-t border-line pt-2.5">
          <dt className="flex-1 font-semibold">Our rate</dt>
          <dd className="w-16 text-right font-semibold tabular-nums">
            {formatRate(model.rate_pct)}
          </dd>
        </div>
      </dl>

      <Table>
        <thead>
          <tr>
            <Th>Scorecard</Th>
            <Th>What we see</Th>
            <Th align="right">Points</Th>
          </tr>
        </thead>
        <tbody>
          {model.factors.map((f) => (
            <tr key={f.factor}>
              <Td>{f.factor}</Td>
              <Td className="text-muted">{f.value}</Td>
              <Td align="right">
                {f.points} <span className="text-subtle">/ {f.max_points}</span>
              </Td>
            </tr>
          ))}
          <tr>
            <Td className="font-semibold">Score</Td>
            <Td className="text-muted">Rating {model.rating}</Td>
            <Td align="right" className="font-semibold">
              {model.score}{" "}
              <span className="font-normal text-subtle">/ 100</span>
            </Td>
          </tr>
        </tbody>
      </Table>
      <p className="px-5 py-3 text-xs text-subtle">
        The score reads activity records, not accounts: we do not know this
        NGO's income, debt or reserves. Rates, default probabilities and
        premiums are placeholder assumptions.
      </p>
    </div>
  );
}
