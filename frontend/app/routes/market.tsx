import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { Page } from "~/components/layout/AppHeader";
import { RatingBadge } from "~/components/market/RatingBadge";
import { Card } from "~/components/ui/Card";
import { SearchInput, Select } from "~/components/ui/Field";
import { Notice, Skeleton } from "~/components/ui/Notice";
import { Table, Td, Th, WIDE_ONLY } from "~/components/ui/Table";
import { type MarketSort, fetchMarket } from "~/lib/api";
import { formatNumber, formatRate, plural } from "~/lib/format";
import { ngoPath } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";
import { useAsync, useDebounced } from "~/lib/useAsync";

export function meta() {
  return [{ title: `Market · ${APP_NAME}` }];
}

const PAGE_SIZE = 50;

const SORTS: [MarketSort, string][] = [
  ["rate", "Lowest rate"],
  ["rating", "Best rating"],
  ["activity", "Most activity"],
  ["impact", "Most places improved"],
  ["quotes", "Most quoted"],
  ["name", "Name"],
];
const isSort = (value: string | null): value is MarketSort =>
  SORTS.some(([id]) => id === value);

/** Every rated NGO as a borrower: our rate, the market's rate, and how many have quoted. */
export default function MarketPage() {
  // Search and order are kept in state and mirrored to the address, so the back button
  // returns to the same list.
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const fromAddress = params.get("sort");
  const [sort, setSort] = useState<MarketSort>(
    isSort(fromAddress) ? fromAddress : "rate",
  );
  const [limit, setLimit] = useState(PAGE_SIZE);
  const query = useDebounced(q, 200);
  const result = useAsync(
    () => fetchMarket(query, sort, limit),
    [query, sort, limit],
    { keepPrevious: true },
  );

  const show = (text: string, order: MarketSort) => {
    setQ(text);
    setSort(order);
    setLimit(PAGE_SIZE);
    setParams(
      { ...(text && { q: text }), ...(order !== "rate" && { sort: order }) },
      { replace: true },
    );
  };

  return (
    <Page>
      <h1 className="text-3xl font-semibold tracking-tight">Market</h1>

      <div className="mt-6 flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <SearchInput
            value={q}
            onChange={(text) => show(text, sort)}
            placeholder="Search NGOs"
          />
        </div>
        <Select
          label="Sort by"
          value={sort}
          onChange={(order) => show(q, order as MarketSort)}
        >
          {SORTS.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </Select>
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
                  <Th align="right" className={WIDE_ONLY}>
                    Our rate
                  </Th>
                  <Th align="right">Market rate</Th>
                  <Th align="right" className={WIDE_ONLY}>
                    Activity
                  </Th>
                  <Th align="right" className={WIDE_ONLY}>
                    Places improved
                  </Th>
                  <Th align="right" className={WIDE_ONLY}>
                    Quotes
                  </Th>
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
                    <Td align="right" className={`text-muted ${WIDE_ONLY}`}>
                      {formatRate(ngo.model_rate_pct)}
                    </Td>
                    <Td align="right" className="font-semibold">
                      {formatRate(ngo.market_rate_pct)}
                    </Td>
                    <Td align="right" className={`text-muted ${WIDE_ONLY}`}>
                      {formatNumber(ngo.activities)}
                    </Td>
                    <Td align="right" className={`text-muted ${WIDE_ONLY}`}>
                      {ngo.districts_measured
                        ? `${ngo.districts_improved} of ${ngo.districts_measured}`
                        : "–"}
                    </Td>
                    <Td align="right" className={`text-muted ${WIDE_ONLY}`}>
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
