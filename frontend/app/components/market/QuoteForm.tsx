import { useState } from "react";
import { Link } from "react-router";

import { useAccount } from "~/lib/account";
import { type MarketBook, postQuote } from "~/lib/api";
import { formatRate } from "~/lib/format";
import { ACCOUNT_PATH } from "~/lib/paths";

/**
 * Enter the yearly rate at which you would lend to this NGO. The quote puts the NGO in the
 * account's portfolio; a new one replaces the last. Without an account, a link to sign in.
 */
export function QuoteForm({
  ngoId,
  onQuoted,
}: {
  ngoId: string;
  /** Called with the book as it is after the quote. */
  onQuoted: (book: MarketBook) => void;
}) {
  const { account, refresh } = useAccount();
  const mine = account?.portfolio.find((h) => h.id === ngoId);
  const [text, setText] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "failed">(
    "idle",
  );
  const rate = Number(text.replace(",", "."));
  const valid = text.trim() !== "" && rate >= 0 && rate <= 100;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!valid || state === "sending") return;
    setState("sending");
    try {
      onQuoted(await postQuote(ngoId, rate));
      refresh(); // the portfolio and its scores follow the quote
      setText("");
      setState("sent");
    } catch {
      setState("failed");
    }
  };

  if (!account) {
    return (
      <Link
        to={ACCOUNT_PATH}
        className="inline-flex h-10 items-center rounded-lg bg-ink px-4 text-sm font-medium text-surface"
      >
        Sign in to quote
      </Link>
    );
  }
  return (
    <form onSubmit={submit}>
      <label htmlFor="quote" className="text-sm font-medium">
        At what yearly rate would you lend to this NGO?
      </label>
      <div className="mt-2 flex items-center gap-2">
        <div className="relative">
          <input
            id="quote"
            inputMode="decimal"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setState("idle");
            }}
            placeholder="7.5"
            className="h-10 w-28 rounded-lg border border-line bg-surface pl-3 pr-8 text-sm tabular-nums shadow-card"
          />
          <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-sm text-subtle">
            %
          </span>
        </div>
        <button
          type="submit"
          disabled={!valid || state === "sending"}
          className="h-10 rounded-lg bg-ink px-4 text-sm font-medium text-surface transition-opacity disabled:opacity-40"
        >
          {state === "sending" ? "Sending…" : "Quote"}
        </button>
      </div>
      <p className="mt-2 text-xs text-subtle" role="status">
        {state === "sent" && "In your portfolio."}
        {state === "failed" && "The quote was not saved. Try again."}
        {state === "idle" &&
          (text.trim() !== "" && !valid
            ? "A rate between 0 and 100 per cent."
            : mine
              ? `Your quote: ${formatRate(mine.my_rate_pct)}`
              : "")}
      </p>
    </form>
  );
}
