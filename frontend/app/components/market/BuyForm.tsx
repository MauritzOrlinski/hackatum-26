import { useState } from "react";
import { Link } from "react-router";

import { useAccount } from "~/lib/account";
import {
  type MarketBook,
  buyPosition,
  fetchBook,
  withdrawQuote,
} from "~/lib/api";
import { formatEur, formatRate } from "~/lib/format";
import { ACCOUNT_PATH } from "~/lib/paths";

const field =
  "h-10 w-full rounded-lg border border-line bg-surface px-3 text-sm tabular-nums shadow-card";

/**
 * Buy a position in this NGO: the rate at which you would lend, how much, and how sure you
 * are. It replaces the position you have, and counts in the market rate by amount and
 * confidence. Cancelling takes it out again. Without an account, a link to sign in.
 */
export function BuyForm({
  book,
  onChange,
}: {
  book: MarketBook;
  /** Called with the book as it is after buying or cancelling. */
  onChange: (book: MarketBook) => void;
}) {
  const { account, setAccount, refresh } = useAccount();
  const mine = account?.portfolio.find((h) => h.id === book.id);
  const [rate, setRate] = useState(
    String(mine?.my_rate_pct ?? book.market_rate_pct),
  );
  const [amount, setAmount] = useState(String(mine?.amount_eur ?? 100));
  const [confidence, setConfidence] = useState(
    Math.round((mine?.confidence ?? 0.7) * 100),
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (!account) {
    return (
      <Link
        to={ACCOUNT_PATH}
        className="inline-flex h-10 items-center rounded-lg bg-ink px-4 text-sm font-medium text-surface"
      >
        Sign in to buy
      </Link>
    );
  }

  // what is not tied up in other NGOs
  const available =
    account.budget_eur - account.invested_eur + (mine?.amount_eur ?? 0);
  const rateValue = Number(rate.replace(",", "."));
  const amountValue = Number(amount.replace(",", "."));
  const valid =
    rate.trim() !== "" &&
    rateValue >= 0 &&
    rateValue <= 100 &&
    amountValue > 0 &&
    amountValue <= available;

  /** Run a change, then show the book and the account as they are afterwards. */
  const run = async (change: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await change();
      onChange(await fetchBook(book.id));
      refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const buy = (event: React.FormEvent) => {
    event.preventDefault();
    if (valid && !busy) {
      run(() => buyPosition(book.id, rateValue, amountValue, confidence / 100));
    }
  };
  const cancel = () => run(() => withdrawQuote(book.id).then(setAccount));

  return (
    <form onSubmit={buy} className="space-y-4">
      <div className="grid grid-cols-2 gap-3">
        <label className="text-xs font-medium text-subtle">
          Rate (% per year)
          <input
            inputMode="decimal"
            value={rate}
            onChange={(e) => setRate(e.target.value)}
            className={`${field} mt-1`}
          />
        </label>
        <label className="text-xs font-medium text-subtle">
          Amount (€, {formatEur(available)} available)
          <input
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            className={`${field} mt-1`}
          />
        </label>
      </div>
      <label className="block text-xs font-medium text-subtle">
        <span className="flex justify-between">
          Confidence
          <span className="tabular-nums text-ink">{confidence}%</span>
        </span>
        <input
          type="range"
          min={5}
          max={100}
          step={5}
          value={confidence}
          onChange={(e) => setConfidence(Number(e.target.value))}
          className="mt-2 w-full accent-ink"
        />
      </label>
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={!valid || busy}
          className="h-10 rounded-lg bg-ink px-5 text-sm font-medium text-surface transition-opacity disabled:opacity-40"
        >
          {mine ? "Update" : "Buy"}
        </button>
        {mine && (
          <>
            <button
              type="button"
              onClick={cancel}
              disabled={busy}
              className="h-10 rounded-lg border border-line bg-surface px-4 text-sm font-medium shadow-card hover:bg-canvas disabled:opacity-40"
            >
              Cancel position
            </button>
            <span className="text-xs text-subtle">
              {formatEur(mine.amount_eur ?? 0)} at{" "}
              {formatRate(mine.my_rate_pct)}
            </span>
          </>
        )}
      </div>
      {error && (
        <p className="text-sm text-muted" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
