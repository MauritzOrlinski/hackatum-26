// Number and text formatting shared by all pages.

/** A count or amount with thousands separators. */
export function formatNumber(value: number, digits = 0): string {
  return value.toLocaleString("en", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

/** Enough digits to read the number, no more: 1,234 · 12.3 · 1.23 · 0.123. */
export function formatAdaptive(value: number): string {
  const a = Math.abs(value);
  const digits = a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3;
  return value.toLocaleString("en", { maximumFractionDigits: digits });
}

/** Like formatAdaptive, with an explicit sign: a change, not a level. */
export function formatSigned(value: number): string {
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  return sign + formatAdaptive(Math.abs(value));
}

export function formatUsd(value: number): string {
  if (value >= 1e9) return `$${(value / 1e9).toFixed(1)} bn`;
  if (value >= 1e6) return `$${(value / 1e6).toFixed(1)} m`;
  if (value >= 1e3) return `$${(value / 1e3).toFixed(0)} k`;
  return `$${value.toFixed(0)}`;
}

/** A whole amount of euros: "€1,000". */
export const formatEur = (value: number) => `€${formatNumber(value)}`;

export const formatPercent = (share: number) => `${(share * 100).toFixed(0)}%`;

/** A yearly interest rate given in per cent: "6.1%". */
export const formatRate = (pct: number) => `${pct.toFixed(1)}%`;

/** "1 district", "3 districts", "1 activity", "2 activities". */
export function plural(
  count: number,
  singular: string,
  pluralForm = `${singular}s`,
): string {
  return `${formatNumber(count)} ${count === 1 ? singular : pluralForm}`;
}
