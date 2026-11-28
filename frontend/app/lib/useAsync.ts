import { useEffect, useState } from "react";

export type Async<T> =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: T };

/**
 * Run `load` whenever `deps` change and expose its state. A response that
 * arrives after the deps changed again is dropped.
 *
 * With `keepPrevious`, the last result stays on screen while the next one
 * loads (a list being filtered should not flash empty).
 */
export function useAsync<T>(
  load: () => Promise<T>,
  deps: unknown[],
  { keepPrevious = false } = {},
): Async<T> {
  const [state, setState] = useState<Async<T>>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    if (!keepPrevious) setState({ status: "loading" });
    load()
      .then((data) => !cancelled && setState({ status: "ready", data }))
      .catch(
        (e: Error) =>
          !cancelled && setState({ status: "error", message: e.message }),
      );
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return state;
}

/** `value`, but only after it has stopped changing for `delayMs`. */
export function useDebounced<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}
