import { Link, useSearchParams } from "react-router";

import { useState } from "react";

import { Page } from "~/components/layout/AppHeader";
import { OrderBook } from "~/components/market/OrderBook";
import { QuoteForm } from "~/components/market/QuoteForm";
import { RateBreakdown } from "~/components/market/RateBreakdown";
import { RatingBadge } from "~/components/market/RatingBadge";
import { RepaymentCheck } from "~/components/market/RepaymentCheck";
import { DistrictsCard } from "~/components/organisation/DistrictsCard";
import { EstimateList } from "~/components/organisation/EstimateList";
import { ProjectsCard } from "~/components/organisation/ProjectsCard";
import { Badge } from "~/components/ui/Badge";
import { Card, CardHeader } from "~/components/ui/Card";
import { ArrowLeftIcon } from "~/components/ui/icons";
import { Notice, Skeleton } from "~/components/ui/Notice";
import { Stat } from "~/components/ui/Stat";
import {
  fetchBook,
  fetchOrganisation,
  type MarketBook,
  type OrganisationProfile,
} from "~/lib/api";
import { formatNumber, formatRate, formatUsd } from "~/lib/format";
import { countryLabel, orgTypeLabel } from "~/lib/labels";
import { MARKET_PATH, ngoPath } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";
import { useAsync } from "~/lib/useAsync";

export function meta() {
  return [{ title: `NGO · ${APP_NAME}` }];
}

const MAX_COUNTRIES = 6;

/** One NGO in the market: its rate and quotes, then what it does and what the data says. */
export default function NgoPage() {
  const [params] = useSearchParams();
  const id = params.get("id") ?? "";
  const state = useAsync(
    async () => ({
      // either can be missing: organisations we do not rate have no book, and NGOs known
      // only from the activity dataset have no profile
      profile: await fetchOrganisation(id).catch(() => null),
      book: await fetchBook(id).catch(() => null),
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
          (state.data.profile ? (
            <Profile
              key={id}
              profile={state.data.profile}
              initialBook={state.data.book}
            />
          ) : state.data.book ? (
            <BookOnly key={id} initialBook={state.data.book} />
          ) : (
            <Notice>This organisation could not be loaded.</Notice>
          ))}
      </div>
    </Page>
  );
}

/** Rate, quote form and order book of a rated NGO. */
function MarketSection({
  book,
  onQuoted,
}: {
  book: MarketBook;
  onQuoted: (book: MarketBook) => void;
}) {
  const { market } = book;
  return (
    <section className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Market rate"
          value={formatRate(book.market_rate_pct)}
          note={
            market.n_quotes
              ? `our rate and ${market.n_quotes} ${market.n_quotes === 1 ? "quote" : "quotes"}`
              : "no quotes yet: our rate"
          }
        />
        <Stat
          label="Our rate"
          value={formatRate(book.model_rate_pct)}
          note={`rating ${book.rating}, from its record`}
        />
        <Stat
          label="Median quote"
          value={
            market.median_quote_pct === null
              ? "–"
              : formatRate(market.median_quote_pct)
          }
          note={
            market.low_pct === null
              ? "nobody has quoted"
              : `from ${formatRate(market.low_pct)} to ${formatRate(market.high_pct!)}`
          }
        />
        <Stat
          label="Default risk the market implies"
          value={`${(market.implied_default_probability * 100).toFixed(1)}%`}
          note={`ours: ${(book.model.probability_of_default * 100).toFixed(1)}% a year`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Order book"
            description="Each dot is one quote. Our rate counts like five quotes; the more people quote, the more the market rate follows them."
          />
          <div className="space-y-5 p-5">
            <QuoteForm ngoId={book.id} onQuoted={onQuoted} />
            <OrderBook book={book} />
          </div>
        </Card>
        <Card>
          <CardHeader title="How our rate is built" />
          <RateBreakdown book={book} />
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Could it repay?"
          description={`Stress-tests a loan at this NGO's market rate of ${formatRate(book.market_rate_pct)} and turns the result into a default rate.`}
        />
        <RepaymentCheck ngoId={book.id} />
      </Card>
    </section>
  );
}

/** An NGO we can rate but have no activity profile for: its rate, quotes and order book. */
function BookOnly({ initialBook }: { initialBook: MarketBook }) {
  const [book, setBook] = useState(initialBook);
  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">{book.name}</h1>
        <div className="mt-3">
          <RatingBadge rating={book.rating} />
        </div>
      </header>
      <MarketSection book={book} onQuoted={setBook} />
    </div>
  );
}

function Profile({
  profile,
  initialBook,
}: {
  profile: OrganisationProfile;
  initialBook: MarketBook | null;
}) {
  const [book, setBook] = useState(initialBook);
  const {
    organisation: org,
    summary,
    estimates,
    projects,
    districts,
  } = profile;
  const hasEstimate = estimates.some((e) => e.level !== "output");
  const years = summary.first_year
    ? `${summary.first_year}–${Math.min(summary.last_year!, new Date().getFullYear())}`
    : null;

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">{org.name}</h1>
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <Badge tone={org.org_type ? "accent" : "outline"}>
            {org.org_type ? orgTypeLabel(org.org_type) : "Type not reported"}
          </Badge>
          {summary.countries.slice(0, MAX_COUNTRIES).map((c) => (
            <Badge key={c}>{countryLabel(c)}</Badge>
          ))}
          {summary.countries.length > MAX_COUNTRIES && (
            <Badge>+{summary.countries.length - MAX_COUNTRIES} countries</Badge>
          )}
          {years && <Badge tone="outline">{years}</Badge>}
          {book && <RatingBadge rating={book.rating} />}
        </div>
        {org.same_name.length > 0 && (
          <p className="mt-3 text-xs text-muted">
            Also listed separately as{" "}
            {org.same_name.map((other, i) => (
              <span key={other.id}>
                {i > 0 && ", "}
                <Link
                  to={ngoPath(other.id)}
                  className="text-accent hover:underline"
                >
                  {other.name} ({other.id})
                </Link>
              </span>
            ))}
            . Their records are not merged into this page.
          </p>
        )}
      </header>

      {book ? (
        <MarketSection book={book} onQuoted={setBook} />
      ) : (
        <Notice>
          Not rated as a borrower: only NGOs are, and this organisation is not
          recorded as one.
        </Notice>
      )}

      <h2 className="text-xl font-semibold tracking-tight">What it does</h2>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Activities and projects"
          value={formatNumber(summary.activities)}
        />
        <Stat label="Water points" value={formatNumber(summary.water_points)} />
        <Stat
          label="Districts with a located activity"
          value={formatNumber(summary.districts)}
        />
        <Stat
          label="Budget of its activities"
          value={summary.budget_usd ? formatUsd(summary.budget_usd) : "–"}
          note={
            summary.budget_usd
              ? `${summary.activities_with_budget} of ${summary.activities} report one; shared with partners`
              : "none reported"
          }
        />
      </div>

      <section>
        <h2 className="text-xl font-semibold tracking-tight">
          What the data says
        </h2>
        <p className="mb-4 mt-2 max-w-3xl text-sm text-muted">
          Counts come from registries. Estimates compare an organisation's water
          points with other points nearby, or satellite measurements before and
          after a start date with a comparison area. They are observational:
          "evidence found" means the numbers differ in the right direction
          beyond chance, not that the organisation is proven to have caused it.
        </p>
        {!hasEstimate && (
          <div className="mb-4">
            <Notice>
              No estimate is possible for this organisation yet. That needs
              water points with a known status and age in a district where
              others have them too, a site with a known start date and a
              comparison ring, or located activities in forest or energy.
            </Notice>
          </div>
        )}
        <EstimateList estimates={estimates} />
      </section>

      <ProjectsCard
        projects={projects}
        total={summary.activities}
        waterPoints={summary.water_points}
      />
      {districts.length > 0 && <DistrictsCard districts={districts} />}
    </div>
  );
}
