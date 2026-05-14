import { Card, CardTitle } from "../ui/Card";
import { ReasonLine } from "../ui/ReasonLine";
import { fmtTime } from "../../lib/format";
import type { PlanDecision } from "../../lib/types";

// ux_plan.md §2 Section A — "Decisions, NOT tasks". Leads the screen.
export function DecisionsSection({ decisions }: { decisions: PlanDecision[] }) {
  if (decisions.length === 0) {
    return null;
  }
  return (
    <Card>
      <CardTitle>We adjusted your plan today</CardTitle>
      <ul className="mt-3 space-y-3">
        {decisions.map((d, i) => (
          <li key={i}>
            <p className="text-sm text-cocoa-900">
              <span className="font-medium">{verbFor(d)}</span>{" "}
              {d.from && d.to && (
                <span className="tabular text-cocoa-500">{fmtTime(d.from)} → {fmtTime(d.to)}</span>
              )}
            </p>
            <ReasonLine>{d.reason}</ReasonLine>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function verbFor(d: PlanDecision): string {
  switch (d.kind) {
    case "moved": return "Moved a block";
    case "added": return "Added a block";
    case "dropped": return "Dropped a block";
    case "shortened": return "Shortened a block";
    case "lengthened": return "Lengthened a block";
    case "kept": return "Kept yesterday's block";
    default: return "Adjusted";
  }
}
