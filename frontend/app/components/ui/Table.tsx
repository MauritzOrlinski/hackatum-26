// Table parts with the shared look: quiet header, hairline rows, right-aligned numbers.

import type { ReactNode } from "react";

type Align = "left" | "right";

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
}: {
  children: ReactNode;
  align?: Align;
}) {
  return (
    <th
      className={`whitespace-nowrap border-b border-line px-5 py-2.5 text-xs font-medium text-subtle ${align === "right" ? "text-right" : "text-left"}`}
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
      className={`border-b border-line/70 px-5 py-3 align-top ${align === "right" ? "text-right tabular-nums" : ""} ${className}`}
    >
      {children}
    </td>
  );
}
