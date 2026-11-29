import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { Page } from "~/components/layout/AppHeader";
import { ContributionSummary } from "~/components/market/ContributionSummary";
import { ImpactSummary } from "~/components/market/ImpactSummary";
import { OrderBook } from "~/components/market/OrderBook";
import { BuyForm } from "~/components/market/BuyForm";
import { RateBreakdown } from "~/components/market/RateBreakdown";
import { RatingBadge } from "~/components/market/RatingBadge";
import { RepaymentCheck } from "~/components/market/RepaymentCheck";
import { Card, CardHeader } from "~/components/ui/Card";
import { ChevronDownIcon, ArrowLeftIcon } from "~/components/ui/icons";
import { Notice, Skeleton } from "~/components/ui/Notice";
import { Stat } from "~/components/ui/Stat";
import { useAccount } from "~/lib/account";
import {
  type Contribution,
  type Estimate,
  type MarketBook,
  fetchBook,
  fetchContribution,
  fetchOrganisation,
  setTracked,
} from "~/lib/api";
import { formatRate } from "~/lib/format";
import { MARKET_PATH, orgMapPath } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";
import { useAsync } from "~/lib/useAsync";

export function meta() {
  return [{ title: `NGO · ${APP_NAME}` }];
}

/** One NGO in the market: its rates and quotes, and what is measured of its work. */
export default function NgoPage() {
  const [params] = useSearchParams();
  const id = params.get("id") ?? "";
  const state = useAsync(
    async () => ({
      // either can be missing: organisations we do not rate have no book, and NGOs known
      // only from the activity dataset have no profile
      profile: await fetchOrganisation(id).catch(() => null),
      book: await fetchBook(id).catch(() => null),
      contribution: await fetchContribution(id).catch(() => null),
    }),
    [id],
  );

  return (
    <Page>
      <Link
        to={MARKET_PATH}
        className="inline-flex items-center gap-1 text-sm font-medium text-muted hover:text-ink"
      >
        <ArrowLeftIcon /> Market
      </Link>
      <div className="mt-4">
        {state.status === "loading" && <Skeleton lines={8} />}
        {state.status === "error" && (
          <Notice>This organisation could not be loaded.</Notice>
        )}
        {state.status === "ready" &&
          (state.data.profile || state.data.book ? (
            <NgoView
              key={id}
              id={id}
              name={
                state.data.book?.name ??
                state.data.profile?.organisation.name ??
                id
              }
              initialBook={state.data.book}
              estimates={state.data.profile?.estimates ?? []}
              contribution={state.data.contribution}
            />
          ) : (
            <Notice>This organisation could not be loaded.</Notice>
          ))}
      </div>
    </Page>
  );
}

function NgoView({
  id,
  name,
  initialBook,
  estimates,
  contribution,
}: {
  id: string;
  name: string;
  /** Null for an organisation that is not rated: only NGOs are. */
  initialBook: MarketBook | null;
  estimates: Estimate[];
  /** Null without a located activity. */
  contribution: Contribution | null;
}) {
  const [book, setBook] = useState(initialBook);
  const { account } = useAccount();
  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center gap-3">
        <h1 className="text-3xl font-semibold tracking-tight">{name}</h1>
        {book && <RatingBadge rating={book.rating} />}
        <div className="ml-auto flex items-center gap-2">
          {/* only where there is something to see: an NGO with a located activity */}
          {contribution && (
            <Link to={orgMapPath(id, name)} className={headerButton}>
              To map
            </Link>
          )}
          {book && <TrackButton ngoId={book.id} />}
        </div>
      </header>

      {book ? (
        <Rates book={book} />
      ) : (
        <Notice>
          Not rated as a borrower: only NGOs are, and this organisation is not
          recorded as one.
        </Notice>
      )}

      <div className="grid items-start gap-4 lg:grid-cols-2">
        {book && (
          <Card>
            <CardHeader title={account ? "Buy" : "Quotes"} />
            <div className="space-y-5 p-5">
              {/* remounted when the account arrives, so the form starts from its position */}
              <BuyForm
                key={String(account?.account.name)}
                book={book}
                onChange={setBook}
              />
              <OrderBook book={book} />
            </div>
          </Card>
        )}
        <Card>
          <CardHeader title="Impact" />
          <ContributionSummary contribution={contribution} />
          {estimates.length > 0 && (
            <div className="border-t border-line">
              <ImpactSummary estimates={estimates} />
            </div>
          )}
        </Card>
      </div>

      {book && (
        <div className="space-y-2">
          <Details title="How our rate is built">
            <RateBreakdown book={book} />
          </Details>
          <Details title="Could it repay a loan?">
            <RepaymentCheck ngoId={book.id} />
          </Details>
        </div>
      )}
    </div>
  );
}

const headerButton =
  "inline-flex h-9 items-center rounded-lg border border-line bg-surface px-3 text-sm font-medium shadow-card hover:bg-canvas";

/** Follow or stop following the NGO; only shown to a signed-in account. */
function TrackButton({ ngoId }: { ngoId: string }) {
  const { account, setAccount } = useAccount();
  if (!account) return null;
  const tracked = account.trackers.some((t) => t.id === ngoId);
  return (
    <button
      type="button"
      onClick={() => setTracked(ngoId, !tracked).then(setAccount)}
      className={headerButton}
    >
      {tracked ? "Tracking" : "Track"}
    </button>
  );
}

/** The three numbers the page is about. */
function Rates({ book }: { book: MarketBook }) {
  const { market } = book;
  return (
    <div className="grid grid-cols-3 gap-2 sm:gap-3">
      <Stat
        label="Market rate"
        value={formatRate(book.market_rate_pct)}
        note={
          market.n_quotes
            ? `from our rate and ${market.n_quotes} ${market.n_quotes === 1 ? "quote" : "quotes"}`
            : "no quotes yet"
        }
      />
      <Stat label="Our rate" value={formatRate(book.model_rate_pct)} />
      <Stat
        label="Median quote"
        value={
          market.median_quote_pct === null
            ? "–"
            : formatRate(market.median_quote_pct)
        }
      />
    </div>
  );
}

/** A section that stays folded until asked for. */
function Details({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <details className="group rounded-2xl border border-line bg-surface shadow-card">
      <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-3.5 text-sm font-medium">
        {title}
        <span className="text-muted transition-transform group-open:rotate-180">
          <ChevronDownIcon />
        </span>
      </summary>
      <div className="border-t border-line">{children}</div>
    </details>
  );
}
