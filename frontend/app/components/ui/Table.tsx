// Table parts with the shared look: quiet header, hairline rows, right-aligned numbers.
// On a phone a table keeps only its main columns: the others get WIDE_ONLY.

import type { ReactNode } from "react";

type Align = "left" | "right";

/** For the cells of a column that is left out on a phone. */
export const WIDE_ONLY = "hidden sm:table-cell";

export function Table({ children }: { children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">{children}</table>
    </div>
  );
}

export function Th({
  children,
  align = "left",
  className = "",
}: {
  children: ReactNode;
  align?: Align;
  className?: string;
}) {
  return (
    <th
      className={`whitespace-nowrap border-b border-line px-3 py-2.5 text-xs font-medium text-subtle sm:px-5 ${align === "right" ? "text-right" : "text-left"} ${className}`}
    >
      {children}
    </th>
  );
}

export function Td({
  children,
  align = "left",
  className = "",
}: {
  children: ReactNode;
  align?: Align;
  className?: string;
}) {
  return (
    <td
      className={`border-b border-line/70 px-3 py-3 align-top sm:px-5 ${align === "right" ? "text-right tabular-nums" : ""} ${className}`}
    >
      {children}
    </td>
  );
}
