import { Badge } from "~/components/ui/Badge";

/** The scorecard rating, A (safest) to E. The letter carries the meaning, the tone only helps. */
export function RatingBadge({ rating }: { rating: string }) {
  const tone = rating <= "B" ? "good" : rating === "C" ? "neutral" : "warn";
  return <Badge tone={tone}>Rating {rating}</Badge>;
}
