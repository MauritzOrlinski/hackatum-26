import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { Page } from "~/components/layout/AppHeader";
import { RatingBadge } from "~/components/market/RatingBadge";
import { Card } from "~/components/ui/Card";
import { SearchInput, Select } from "~/components/ui/Field";
import { Notice, Skeleton } from "~/components/ui/Notice";
import { Table, Td, Th, WIDE_ONLY } from "~/components/ui/Table";
import { type MarketRow, type MarketSort, fetchMarket } from "~/lib/api";
import { formatNumber, formatRate, plural } from "~/lib/format";
import { ngoPath } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";
import { useDebounced } from "~/lib/useAsync";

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

/**
 * The market list for a search and an order, loaded a page at a time: `more` fetches the
 * next page and adds it to the rows. A new search or order starts again from the top.
 */
function useMarketList(query: string, sort: MarketSort) {
  const [state, setState] = useState<{
    key: string;
    rows: MarketRow[];
    total: number;
    status: "loading" | "ready" | "error";
  }>({ key: "", rows: [], total: 0, status: "loading" });
  const [request, setRequest] = useState(0); // counts up on every `more`
  const key = `${sort}\n${query}`;

  useEffect(() => {
    let cancelled = false;
    setState((s) => ({ ...s, status: "loading" }));
    // the rows on screen belong to an older search or order: start over
    const offset = state.key === key ? state.rows.length : 0;
    fetchMarket(query, sort, PAGE_SIZE, offset)
      .then((page) => {
        if (cancelled) return;
        setState((s) => ({
          key,
          rows: offset === 0 ? page.ngos : [...s.rows, ...page.ngos],
          total: page.total,
          status: "ready",
        }));
      })
      .catch(() => !cancelled && setState((s) => ({ ...s, status: "error" })));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, request]);

  return { ...state, more: () => setRequest((n) => n + 1) };
}

/** An invisible line that calls `then` once, when it scrolls into view (or nearly). */
function WhenVisible({ then }: { then: () => void }) {
  const line = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        then();
      },
      { rootMargin: "400px" },
    );
    if (line.current) observer.observe(line.current);
    return () => observer.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return <div ref={line} aria-hidden="true" />;
}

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
  const query = useDebounced(q, 200);
  const list = useMarketList(query, sort);

  const show = (text: string, order: MarketSort) => {
    setQ(text);
    setSort(order);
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
        {list.status === "loading" && list.rows.length === 0 && (
          <div className="p-5">
            <Skeleton lines={8} />
          </div>
        )}
        {list.status === "error" && list.rows.length === 0 && (
          <div className="p-5">
            <Notice>The market could not be loaded.</Notice>
          </div>
        )}
        {list.status === "ready" && list.rows.length === 0 && (
          <p className="p-5 text-sm text-muted">No NGO matches.</p>
        )}
        {list.rows.length > 0 && (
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
                {list.rows.map((ngo) => (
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
                {list.rows.length} of {plural(list.total, "NGO")}
              </span>
              {list.status === "loading" && <span>Loading…</span>}
              {list.status === "error" && (
                <button
                  type="button"
                  onClick={list.more}
                  className="font-medium text-accent hover:underline"
                >
                  Could not load more. Try again
                </button>
              )}
            </div>
            {/* reaching this line while scrolling loads the next page */}
            {list.rows.length < list.total && (
              <WhenVisible key={list.rows.length} then={list.more} />
            )}
          </>
        )}
      </Card>
    </Page>
  );
}
