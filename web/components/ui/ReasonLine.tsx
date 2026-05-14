// Every scheduling decision MUST cite a reason — ux_plan.md §11.
// Strings are scrubbed of internal agent terminology (negotiator etc.)
// before rendering — those words leak from the LLM outputs and confuse users.

import { cleanReason } from "../../lib/format";

export function ReasonLine({ children }: { children: React.ReactNode }) {
  const clean = typeof children === "string" ? cleanReason(children) : children;
  return (
    <p className="mt-1 text-xs leading-snug text-cocoa-500">
      <span className="font-medium text-cocoa-700">Reason:</span> {clean}
    </p>
  );
}
