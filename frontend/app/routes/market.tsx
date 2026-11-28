import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { Page } from "~/components/layout/AppHeader";
import { RatingBadge } from "~/components/market/RatingBadge";
import { Card } from "~/components/ui/Card";
import { SearchInput } from "~/components/ui/Field";
import { Notice, Skeleton } from "~/components/ui/Notice";
import { Table, Td, Th } from "~/components/ui/Table";
import { fetchMarket } from "~/lib/api";
import { formatNumber, formatRate, plural } from "~/lib/format";
import { ngoPath } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";
import { useAsync, useDebounced } from "~/lib/useAsync";

export function meta() {
  return [{ title: `Market · ${APP_NAME}` }];
}

const PAGE_SIZE = 50;

/** Every rated NGO as a borrower: our rate, the market's rate, and how many have quoted. */
export default function MarketPage() {
  // The search is kept in state and mirrored to the address, so the back button
  // returns to the same list.
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [limit, setLimit] = useState(PAGE_SIZE);
  const query = useDebounced(q, 200);
  const result = useAsync(() => fetchMarket(query, limit), [query, limit], {
    keepPrevious: true,
  });

  const search = (text: string) => {
    setQ(text);
    setLimit(PAGE_SIZE);
    setParams(text ? { q: text } : {}, { replace: true });
  };

  return (
    <Page>
      <h1 className="text-3xl font-semibold tracking-tight">Market</h1>
      <p className="mt-2 max-w-3xl text-sm text-muted">
        Every NGO as a borrower. Our rate comes from its record; the market rate
        moves as people quote the rate at which they would lend. Lowest market
        rate first.
      </p>

      <div className="mt-6 max-w-sm">
        <SearchInput value={q} onChange={search} placeholder="Search NGOs" />
      </div>

      <Card className="mt-4">
        {result.status === "loading" && (
          <div className="p-5">
            <Skeleton lines={8} />
          </div>
        )}
        {result.status === "error" && (
          <div className="p-5">
            <Notice>The market could not be loaded.</Notice>
          </div>
        )}
        {result.status === "ready" && (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>NGO</Th>
                  <Th>Rating</Th>
                  <Th align="right">Our rate</Th>
                  <Th align="right">Market rate</Th>
                  <Th align="right">Quotes</Th>
                </tr>
              </thead>
              <tbody>
                {result.data.ngos.map((ngo) => (
                  <tr key={ngo.id} className="hover:bg-canvas">
                    <Td>
                      <Link
                        to={ngoPath(ngo.id)}
                        className="font-medium text-ink hover:text-accent"
                      >
                        {ngo.name}
                      </Link>
                    </Td>
                    <Td>
                      <RatingBadge rating={ngo.rating} />
                    </Td>
                    <Td align="right" className="text-muted">
                      {formatRate(ngo.model_rate_pct)}
                    </Td>
                    <Td align="right" className="font-semibold">
                      {formatRate(ngo.market_rate_pct)}
                    </Td>
                    <Td align="right" className="text-muted">
                      {formatNumber(ngo.n_quotes)}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <div className="flex items-center justify-between px-5 py-3 text-xs text-subtle">
              <span>
                {result.data.ngos.length} of {plural(result.data.total, "NGO")}
              </span>
              {result.data.ngos.length < result.data.total && (
                <button
                  type="button"
                  onClick={() => setLimit(limit + PAGE_SIZE)}
                  className="font-medium text-accent hover:underline"
                >
                  Show more
                </button>
              )}
            </div>
          </>
        )}
      </Card>
    </Page>
  );
}
