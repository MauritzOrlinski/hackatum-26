import { Badge } from "~/components/ui/Badge";
import { CheckIcon, MinusIcon, TildeIcon } from "~/components/ui/icons";
import type { Evidence } from "~/lib/api";

/** The verdict on an estimate, always as icon and words. A registry count gets a plain tag. */
export function EvidenceBadge({ evidence }: { evidence: Evidence }) {
  switch (evidence) {
    case "evidence found":
      return (
        <Badge tone="good">
          <CheckIcon /> Evidence found
        </Badge>
      );
    case "inconclusive":
      return (
        <Badge tone="warn">
          <TildeIcon /> Inconclusive
        </Badge>
      );
    case "no evidence":
      return (
        <Badge tone="neutral">
          <MinusIcon /> No evidence
        </Badge>
      );
    case "reported":
      return <Badge tone="outline">Reported count</Badge>;
  }
}
