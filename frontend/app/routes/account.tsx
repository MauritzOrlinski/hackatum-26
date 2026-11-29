import { Link } from "react-router";

import { SignInForm } from "~/components/account/SignInForm";
import { Page } from "~/components/layout/AppHeader";
import { RatingBadge } from "~/components/market/RatingBadge";
import { Card, CardHeader } from "~/components/ui/Card";
import { Skeleton } from "~/components/ui/Notice";
import { Stat } from "~/components/ui/Stat";
import { Table, Td, Th, WIDE_ONLY } from "~/components/ui/Table";
import { useAccount } from "~/lib/account";
import {
  type Account,
  type ImpactCount,
  type MarketRow,
  setTracked,
  deleteAccount,
  signOut,
  withdrawQuote,
} from "~/lib/api";
import { formatEur, formatRate, formatSigned, plural } from "~/lib/format";
import { ngoPath } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";

export function meta() {
  return [{ title: `Account · ${APP_NAME}` }];
}

/** The signed-in account: its impact score, portfolio and trackers. Or the sign-in form. */
export default function AccountPage() {
  const { account } = useAccount();
  return (
    <Page>
      {account === undefined && <Skeleton lines={6} />}
      {account === null && <SignInForm />}
      {account && <AccountView account={account} />}
    </Page>
  );
}

function AccountView({ account }: { account: Account }) {
  const { setAccount } = useAccount();
  const { impact } = account;
  return (
    <div className="space-y-6">
      <header className="flex items-center justify-between gap-3">
        <h1 className="text-3xl font-semibold tracking-tight">
          {account.account.name}
        </h1>
        <button
          type="button"
          onClick={() => signOut().then(() => setAccount(null))}
          className="text-sm font-medium text-muted hover:text-ink"
        >
          Sign out
        </button>
      </header>

      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        <Stat
          label="Impact score"
          value={impact.score === null ? "–" : impact.score}
          note={
            impact.measured
              ? `${impact.improved} of ${impact.measured} places improved · chance ${impact.base_score}`
              : "no measured NGO yet"
          }
        />
        <Stat
          label="Invested"
          value={formatEur(account.invested_eur)}
          note={`of ${formatEur(account.budget_eur)} · ${plural(impact.ngos, "NGO")}`}
        />
        <Stat
          label="Your mean rate"
          value={
            account.mean_my_rate_pct === null
              ? "–"
              : formatRate(account.mean_my_rate_pct)
          }
          note={
            account.mean_market_rate_pct !== null &&
            `market ${formatRate(account.mean_market_rate_pct)}`
          }
        />
      </div>

      <Card>
        <CardHeader title="Portfolio" />
        <NgoTable
          rows={account.portfolio}
          empty="Buy a position to add it."
          rateLabel="Your position"
          rate={(h) =>
            `${formatEur(h.amount_eur ?? 0)} at ${formatRate(h.my_rate_pct)}`
          }
          removeLabel="Cancel"
          onRemove={(id) => withdrawQuote(id).then(setAccount)}
        />
      </Card>

      <Card>
        <CardHeader title="Trackers" />
        <NgoTable
          rows={account.trackers}
          empty="Track an NGO to follow its rate."
          rateLabel="Since tracking"
          rate={(t) =>
            `${formatSigned(t.market_rate_pct - t.rate_at_start_pct)} pp`
          }
          removeLabel="Remove"
          onRemove={(id) => setTracked(id, false).then(setAccount)}
        />
      </Card>
      <button
        type="button"
        onClick={() => {
          if (
            window.confirm(
              "Delete your account with all positions and trackers? This cannot be undone.",
            )
          )
            deleteAccount().then(() => setAccount(null));
        }}
        className="text-xs font-medium text-muted hover:text-ink"
      >
        Delete account
      </button>
    </div>
  );
}

/** NGOs of the portfolio or the trackers: the market's view next to the account's own number. */
function NgoTable<T extends MarketRow & { impact: ImpactCount }>({
  rows,
  empty,
  rateLabel,
  rate,
  removeLabel,
  onRemove,
}: {
  rows: T[];
  empty: string;
  rateLabel: string;
  rate: (row: T) => string;
  removeLabel: string;
  onRemove: (id: string) => void;
}) {
  if (rows.length === 0) {
    return <p className="p-5 text-sm text-muted">{empty}</p>;
  }
  return (
    <Table>
      <thead>
        <tr>
          <Th>NGO</Th>
          <Th className={WIDE_ONLY}>Rating</Th>
          <Th align="right">{rateLabel}</Th>
          <Th align="right" className={WIDE_ONLY}>
            Market rate
          </Th>
          <Th align="right" className={WIDE_ONLY}>
            Places improved
          </Th>
          <Th> </Th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id} className="hover:bg-canvas">
            <Td>
              <Link
                to={ngoPath(row.id)}
                className="font-medium text-ink hover:text-accent"
              >
                {row.name}
              </Link>
            </Td>
            <Td className={WIDE_ONLY}>
              <RatingBadge rating={row.rating} />
            </Td>
            <Td align="right" className="font-semibold">
              {rate(row)}
            </Td>
            <Td align="right" className={`text-muted ${WIDE_ONLY}`}>
              {formatRate(row.market_rate_pct)}
            </Td>
            <Td align="right" className={`text-muted ${WIDE_ONLY}`}>
              {row.impact.measured
                ? `${row.impact.improved} of ${row.impact.measured}`
                : "–"}
            </Td>
            <Td align="right">
              <button
                type="button"
                onClick={() => onRemove(row.id)}
                className="text-xs font-medium text-muted hover:text-ink"
              >
                {removeLabel}
              </button>
            </Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
