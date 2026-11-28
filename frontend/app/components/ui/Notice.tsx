import type { ReactNode } from "react";

/** A quiet box for "nothing here", "still loading" and explanations. */
export function Notice({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-xl bg-canvas px-4 py-3 text-sm text-muted">
      {children}
    </p>
  );
}

/** Placeholder lines while content loads. */
export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="animate-pulse space-y-3" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => (
        <div
          key={i}
          className="h-4 rounded bg-line"
          style={{ width: `${90 - ((i * 23) % 45)}%` }}
        />
      ))}
    </div>
  );
}
