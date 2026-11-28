import { useState } from "react";

import { type MarketBook, postQuote } from "~/lib/api";

/** Enter the yearly rate at which you would lend to this NGO. */
export function QuoteForm({
  ngoId,
  onQuoted,
}: {
  ngoId: string;
  /** Called with the book as it is after the quote. */
  onQuoted: (book: MarketBook) => void;
}) {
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
      setText("");
      setState("sent");
    } catch {
      setState("failed");
    }
  };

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
        {state === "sent" && "Your quote is in the book."}
        {state === "failed" && "The quote was not saved. Try again."}
        {state === "idle" &&
          (text.trim() !== "" && !valid
            ? "A rate between 0 and 100 per cent."
            : "A statement of interest, not a commitment of money.")}
      </p>
    </form>
  );
}
