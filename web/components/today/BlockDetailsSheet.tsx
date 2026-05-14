"use client";

import { Button } from "../ui/Button";
import { Pill } from "../ui/Pill";
import { ReasonLine } from "../ui/ReasonLine";
import { Sheet } from "../ui/Sheet";
import { fmtBlockRange } from "../../lib/format";
import { logTask } from "../../lib/endpoints";
import type { PlanBlock, Outcome } from "../../lib/types";

const STATUS_TONE = {
  pending: "neutral",
  done: "good",
  skipped: "bad",
  partial: "warn",
} as const;

const STATUS_BLURB: Record<string, string> = {
  pending: "Not started yet — mark it done or skipped when the time comes.",
  done: "Logged as complete.",
  skipped: "You logged this as skipped.",
  partial: "Logged as partially complete.",
};

const KIND_BLURB: Record<string, string> = {
  exercise: "Movement block. Intensity reflects how hard the planner expects you to push.",
  study: "Focused learning block. Protect it from interruptions if you can.",
  sleep: "Sleep window. Hitting both the start and the duration matters more than either alone.",
  meal: "Eating window. Tags hint at the macro target (protein-focused, light, etc.).",
  meal_prep: "Prep block — sets you up for later meals so they don't slip.",
  work: "Work / study commitment from your fixed schedule.",
  deep_work: "Heads-down work block — avoid context switching here.",
  shallow: "Lower-stakes admin or shallow work.",
  meditation: "Mindfulness / mental reset.",
  mindfulness: "Mindfulness / mental reset.",
  wind_down: "Pre-sleep wind-down. Off screens, calm activity.",
  career: "Career-development block — networking, applications, learning.",
  meeting: "Scheduled meeting.",
  reflection: "End-of-day reflection slot.",
  other: "Custom block.",
};

// Slide-up sheet that shows everything we know about a block plus the same
// done/skip/modify actions BlockRow has. Used by /today (with task_id +
// onModify) and /tomorrow (read-only preview).
export function BlockDetailsSheet({
  block, open, onClose, onModify, onChanged, mode = "live",
}: {
  block: PlanBlock | null;
  open: boolean;
  onClose: () => void;
  onModify?: (b: PlanBlock) => void;
  onChanged?: () => void;
  mode?: "live" | "preview";
}) {
  if (!block) return null;

  async function logOutcome(outcome: Outcome) {
    if (!block?.task_id) return;
    try {
      await logTask(block.task_id, outcome);
      onChanged?.();
      onClose();
    } catch {
      // Surfacing errors here is handled by the parent's refresh path.
    }
  }

  const titleText = block.title || block.kind.replace(/_/g, " ");

  return (
    <Sheet open={open} onClose={onClose}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-base font-semibold capitalize tracking-tight text-cocoa-900">{titleText}</p>
          <p className="tabular mt-0.5 text-xs text-cocoa-500">
            {fmtBlockRange(block.start, block.end)}
          </p>
        </div>
        {block.status && (
          <Pill tone={STATUS_TONE[block.status] ?? "neutral"}>{block.status}</Pill>
        )}
      </div>

      <div className="mt-3 flex flex-wrap gap-1">
        <span className="rounded-full bg-cream-200 px-2 py-0.5 text-[11px] capitalize text-cocoa-700">
          {block.kind.replace(/_/g, " ")}
        </span>
        {block.intensity && (
          <span className="rounded-full bg-cream-200 px-2 py-0.5 text-[11px] text-cocoa-700">
            intensity: {block.intensity}
          </span>
        )}
        {block.tags?.map((t) => (
          <span key={t} className="rounded-full bg-cream-200 px-2 py-0.5 text-[11px] text-cocoa-700">
            {t}
          </span>
        ))}
      </div>

      {KIND_BLURB[block.kind] && (
        <p className="mt-3 text-xs leading-relaxed text-cocoa-700">{KIND_BLURB[block.kind]}</p>
      )}

      {block.reason && (
        <div className="mt-3 rounded-2xl border border-cream-300 bg-cream-100 px-3 py-2">
          <p className="text-[10px] font-medium uppercase tracking-wider text-brand-700">
            Why this is here
          </p>
          <ReasonLine>{block.reason}</ReasonLine>
        </div>
      )}

      {block.status && (
        <p className="mt-3 text-xs text-cocoa-500">
          {STATUS_BLURB[block.status] ?? `Status: ${block.status}`}
        </p>
      )}

      {mode === "live" && block.status === "pending" && (
        <div className="mt-4 flex items-center justify-end gap-2">
          <Button size="sm" variant="ghost" onClick={() => logOutcome("skipped")}>
            Skip
          </Button>
          {onModify && (
            <Button size="sm" variant="outline" onClick={() => { onModify(block); onClose(); }}>
              Modify
            </Button>
          )}
          <Button size="sm" onClick={() => logOutcome("done")}>
            Mark done
          </Button>
        </div>
      )}
      {(mode !== "live" || block.status !== "pending") && (
        <div className="mt-4 flex justify-end">
          <Button size="sm" variant="ghost" onClick={onClose}>Close</Button>
        </div>
      )}
    </Sheet>
  );
}
