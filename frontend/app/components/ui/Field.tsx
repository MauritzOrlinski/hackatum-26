// Form controls: search box, select, switch.

import type { ReactNode } from "react";

import { ChevronDownIcon, SearchIcon } from "./icons";

const control =
  "h-9 rounded-lg border border-line bg-surface text-sm text-ink shadow-card transition-colors hover:border-subtle/50";

export function SearchInput({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
}) {
  return (
    <label className="relative block">
      <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-subtle">
        <SearchIcon />
      </span>
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={placeholder}
        className={`${control} w-full pl-9 pr-3 placeholder:text-subtle`}
      />
    </label>
  );
}

export function Select({
  label,
  value,
  onChange,
  children,
}: {
  /** Read by screen readers; the selected option is the visible label. */
  label: string;
  value: string;
  onChange: (value: string) => void;
  children: ReactNode;
}) {
  return (
    <span className="relative inline-block">
      <select
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={`${control} w-full cursor-pointer appearance-none pl-3 pr-8`}
      >
        {children}
      </select>
      <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-subtle">
        <ChevronDownIcon />
      </span>
    </span>
  );
}

export function Switch({
  checked,
  onChange,
  children,
  hint,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  children: ReactNode;
  /** Shown as a tooltip. */
  hint?: string;
}) {
  return (
    <label
      className="flex cursor-pointer items-center gap-2.5 text-sm"
      title={hint}
    >
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="peer sr-only"
      />
      <span className="relative h-5 w-9 shrink-0 rounded-full bg-line transition-colors after:absolute after:left-0.5 after:top-0.5 after:h-4 after:w-4 after:rounded-full after:bg-surface after:shadow after:transition-transform peer-checked:bg-ink peer-checked:after:translate-x-4 peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent" />
      <span>{children}</span>
    </label>
  );
}
