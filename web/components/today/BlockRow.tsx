"use client";

import { useState } from "react";
import { Button } from "../ui/Button";
import { Pill } from "../ui/Pill";
import { ReasonLine } from "../ui/ReasonLine";
import { fmtTimeRangeShort } from "../../lib/format";
import { logTask } from "../../lib/endpoints";
import type { PlanBlock, Outcome } from "../../lib/types";
import { BlockDetailsSheet } from "./BlockDetailsSheet";

const STATUS_TONE = {
  pending: "neutral",
  done: "good",
  skipped: "bad",
  partial: "warn",
} as const;

export function BlockRow({
  block, onModify, onChanged,
}: {
  block: PlanBlock;
  onModify: (b: PlanBlock) => void;
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState<Outcome | null>(null);
  const [open, setOpen] = useState(false);

  async function log(outcome: Outcome, e?: React.MouseEvent) {
    e?.stopPropagation();
    if (!block.task_id) return;
    setBusy(outcome);
    try {
      await logTask(block.task_id, outcome);
      onChanged();
    } finally {
      setBusy(null);
    }
  }

  const titleText = block.title || block.kind.replace(/_/g, " ");

  return (
    <>
      <div
        role="button"
        tabIndex={0}
        onClick={() => setOpen(true)}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen(true); } }}
        className="cursor-pointer rounded-2xl border border-cream-300 bg-cream-100 p-3.5 transition hover:border-taupe-300 hover:shadow-sm hover:shadow-brand-900/[0.04]"
      >
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="truncate text-sm font-medium capitalize text-cocoa-900">{titleText}</p>
            <p className="tabular text-xs text-cocoa-500">{fmtTimeRangeShort(block.start, block.end)}</p>
          </div>
          <Pill tone={STATUS_TONE[block.status]}>{block.status}</Pill>
        </div>

        {block.reason && <ReasonLine>{block.reason}</ReasonLine>}

        {block.status === "pending" && (
          <div className="mt-3 flex items-center justify-end gap-1.5">
            <Button size="sm" variant="ghost" onClick={(e) => log("done", e)} disabled={!!busy}>
              {busy === "done" ? "…" : "Done"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={(e) => { e.stopPropagation(); onModify(block); }}
            >
              Modify
            </Button>
            <Button size="sm" variant="ghost" onClick={(e) => log("skipped", e)} disabled={!!busy}>
              {busy === "skipped" ? "…" : "Skip"}
            </Button>
          </div>
        )}
      </div>
      <BlockDetailsSheet
        block={block}
        open={open}
        onClose={() => setOpen(false)}
        onModify={onModify}
        onChanged={onChanged}
        mode="live"
      />
    </>
  );
}
