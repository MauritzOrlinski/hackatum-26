import type { ReactNode } from "react";

type Tone = "neutral" | "outline" | "accent" | "good" | "warn";

const TONE: Record<Tone, string> = {
  neutral: "bg-canvas text-muted",
  outline: "border border-line text-muted",
  accent: "bg-accent-soft text-accent",
  good: "bg-good-soft text-good",
  warn: "bg-warn-soft text-warn",
};

/** A small pill for a category, a state or a count. */
export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: Tone;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${TONE[tone]}`}
    >
      {children}
    </span>
  );
}
