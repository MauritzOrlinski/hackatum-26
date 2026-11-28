import { useState } from "react";

import {
  type RepaymentCheck as Result,
  type RepaymentInput,
  postRepaymentCheck,
} from "~/lib/api";
import { formatPercent, formatRate, formatUsd } from "~/lib/format";

/** The money fields of the form: key, label, and a hint shown as placeholder. */
const FIELDS: { key: keyof RepaymentInput; label: string; hint: string }[] = [
  { key: "loan_amount", label: "Loan amount", hint: "400000" },
  { key: "years", label: "Years", hint: "5" },
  { key: "annual_income", label: "Yearly income", hint: "1200000" },
  { key: "operating_costs", label: "Yearly operating costs", hint: "1050000" },
  { key: "available_cash", label: "Cash available", hint: "200000" },
  {
    key: "existing_debt_service",
    label: "Yearly payments on existing debt",
    hint: "0",
  },
];

/** A number from a text field; empty or unreadable is "not known". */
const parse = (text: string) => {
  const value = Number(text.replace(/[,\s]/g, ""));
  return text.trim() === "" || Number.isNaN(value) ? null : value;
};

/**
 * Stress-test a loan to this NGO at its market rate with finances typed in by the user.
 * We hold no accounts, so nothing is prefilled and nothing is stored.
 */
export function RepaymentCheck({ ngoId }: { ngoId: string }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [state, setState] = useState<
    | { status: "idle" | "running" }
    | { status: "failed"; message: string }
    | { status: "done"; result: Result }
  >({ status: "idle" });

  const amount = parse(values.loan_amount ?? "");
  const years = parse(values.years ?? "");
  const ready =
    amount !== null &&
    amount > 0 &&
    years !== null &&
    years >= 1 &&
    years <= 30;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!ready || state.status === "running") return;
    setState({ status: "running" });
    try {
      const result = await postRepaymentCheck(ngoId, {
        loan_amount: amount,
        years: Math.round(years),
        annual_income: parse(values.annual_income ?? ""),
        operating_costs: parse(values.operating_costs ?? ""),
        available_cash: parse(values.available_cash ?? ""),
        existing_debt_service: parse(values.existing_debt_service ?? ""),
      });
      setState({ status: "done", result });
    } catch (error) {
      setState({ status: "failed", message: (error as Error).message });
    }
  };

  return (
    <div className="grid gap-6 p-5 lg:grid-cols-2">
      <form onSubmit={submit} className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          {FIELDS.map((field) => (
            <label key={field.key} className="block text-xs text-muted">
              {field.label}
              <input
                inputMode="decimal"
                value={values[field.key] ?? ""}
                onChange={(e) =>
                  setValues({ ...values, [field.key]: e.target.value })
                }
                placeholder={field.hint}
                className="mt-1 h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm tabular-nums text-ink shadow-card placeholder:text-subtle/60"
              />
            </label>
          ))}
        </div>
        <button
          type="submit"
          disabled={!ready || state.status === "running"}
          className="h-10 rounded-lg bg-ink px-4 text-sm font-medium text-surface transition-opacity disabled:opacity-40"
        >
          {state.status === "running" ? "Running…" : "Run the stress test"}
        </button>
        <p className="text-xs text-subtle">
          Amounts in US dollars. We hold no accounts of this NGO: the result is
          only as good as the figures you enter, and nothing is saved.
        </p>
      </form>

      <div aria-live="polite">
        {state.status === "idle" && (
          <p className="text-sm text-muted">
            Enter a loan and the NGO's finances to see how often the loan would
            be repaid across 10,000 scenarios of income swings, late funding and
            cost shocks.
          </p>
        )}
        {state.status === "failed" && (
          <p className="text-sm text-muted">{state.message}</p>
        )}
        {state.status === "done" && <Outcome result={state.result} />}
      </div>
    </div>
  );
}

function Outcome({ result }: { result: Result }) {
  if (result.status === "insufficient_financial_data") {
    return (
      <div className="text-sm">
        <p className="font-medium">Not enough figures to judge.</p>
        <p className="mt-1 text-muted">Still needed:</p>
        <ul className="mt-1 list-disc space-y-0.5 pl-5 text-muted">
          {result.missing_information.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </div>
    );
  }
  if (result.status === "no_cash_flow_capacity") {
    return (
      <p className="text-sm">
        <span className="font-medium">No loan is affordable.</span>{" "}
        <span className="text-muted">
          Operating costs use up the income, so nothing is left to pay a loan
          back.
        </span>
      </p>
    );
  }
  const rows: [string, string, string][] = [
    [
      "Repaid on time",
      result.repaid_share === null ? "–" : formatPercent(result.repaid_share),
      result.repaid_share_range
        ? `of ${result.scenarios?.toLocaleString("en")} scenarios; ${formatPercent(result.repaid_share_range[0])}–${formatPercent(result.repaid_share_range[1])} if conditions are milder or harsher`
        : "",
    ],
    [
      "Default rate per year",
      result.yearly_default_rate === null
        ? "–"
        : `${(result.yearly_default_rate * 100).toFixed(1)}%`,
      result.rate_at_that_risk_pct === null
        ? ""
        : `a fair rate at that risk: ${formatRate(result.rate_at_that_risk_pct)}; the loan was tested at ${formatRate(result.loan_rate_pct)}`,
    ],
    [
      "Debt cover",
      result.dscr_min === null ? "–" : `${result.dscr_min.toFixed(2)}×`,
      "cash flow over yearly payments; lenders usually ask for 1.25× or more",
    ],
    [
      "Largest affordable loan",
      result.max_affordable_loan === null
        ? "–"
        : formatUsd(result.max_affordable_loan),
      "keeps the debt cover at 1.25× in every year",
    ],
  ];
  return (
    <div>
      <p className="text-sm font-medium">Risk: {result.risk_category}</p>
      <dl className="mt-2 divide-y divide-line">
        {rows.map(([label, value, note]) => (
          <div key={label} className="flex items-baseline gap-3 py-2">
            <dt className="w-40 shrink-0 text-sm text-muted">{label}</dt>
            <dd className="min-w-0">
              <span className="text-sm font-semibold tabular-nums">
                {value}
              </span>
              <span className="block text-xs text-subtle">{note}</span>
            </dd>
          </div>
        ))}
      </dl>
      {result.risk_factors.length > 0 && (
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-muted">
          {result.risk_factors.map((factor) => (
            <li key={factor}>{factor}</li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-subtle">
        A stress test under assumed conditions, not a validated probability of
        default.
      </p>
    </div>
  );
}
