import type { ReactNode } from "react";

/** One headline number with its label. */
export function Stat({
  label,
  value,
  note,
}: {
  label: string;
  value: ReactNode;
  note?: ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-line bg-surface p-3 shadow-card sm:p-4">
      <div className="text-xs font-medium text-subtle">{label}</div>
      <div className="mt-1.5 text-xl font-semibold sm:text-2xl tracking-tight tabular-nums">
        {value}
      </div>
      {note && <div className="mt-1 text-xs text-subtle">{note}</div>}
    </div>
  );
}
