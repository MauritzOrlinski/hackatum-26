import type { ReactNode } from "react";

import { CloseIcon } from "./icons";

/** Width of the sheet plus its margin, for the map to keep clear of it. */
export const SHEET_CLEARANCE_PX = 480;

/** A panel floating over the right side of the map, with a fixed header and a scrolling body. */
export function Sheet({
  title,
  subtitle,
  onClose,
  children,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <aside className="absolute inset-y-3 right-3 z-20 flex w-[min(440px,calc(100%-1.5rem))] flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-float">
      <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <h1 className="text-lg font-semibold leading-snug tracking-tight">
            {title}
          </h1>
          {subtitle && <p className="mt-0.5 text-sm text-muted">{subtitle}</p>}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close panel"
          className="-mr-1.5 rounded-lg p-2 text-muted transition-colors hover:bg-canvas hover:text-ink"
        >
          <CloseIcon />
        </button>
      </header>
      <div className="flex-1 overflow-y-auto px-5 py-5">{children}</div>
    </aside>
  );
}

/** Small-caps heading that groups content inside a sheet or card. */
export function Eyebrow({ children }: { children: ReactNode }) {
  return (
    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-subtle">
      {children}
    </h3>
  );
}
