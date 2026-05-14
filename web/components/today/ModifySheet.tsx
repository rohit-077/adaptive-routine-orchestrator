"use client";

import { useState } from "react";
import { Sheet } from "../ui/Sheet";
import { Button } from "../ui/Button";
import { Chip } from "../ui/Toggle";
import { Textarea } from "../ui/Input";
import { ReasonLine } from "../ui/ReasonLine";
import { ErrorBanner } from "../ui/Empty";
import { modifyPlan, acceptPlan } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import { fmtTime, pct } from "../../lib/format";
import type { ModifyAlternative, PlanBlock } from "../../lib/types";

const REASON_HINTS: Array<{ id: string; label: string }> = [
  { id: "cant_do_time", label: "Can't do this time" },
  { id: "low_energy", label: "Low energy" },
  { id: "schedule_clash", label: "Schedule clash" },
  { id: "not_motivated", label: "Not feeling it" },
];

export function ModifySheet({
  open, planId, block, onClose, onAccepted,
}: {
  open: boolean;
  planId: string;
  block: PlanBlock | null;
  onClose: () => void;
  onAccepted: () => void;
}) {
  const [reasonHint, setReasonHint] = useState<string | null>(null);
  const [userNote, setUserNote] = useState("");
  const [alternatives, setAlternatives] = useState<ModifyAlternative[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [escalated, setEscalated] = useState<string | null>(null);

  function reset() {
    setReasonHint(null);
    setUserNote("");
    setAlternatives([]);
    setError(null);
    setEscalated(null);
  }

  async function fetchAlternatives() {
    if (!block) return;
    setBusy(true);
    setError(null);
    try {
      const r = await modifyPlan(planId, {
        block_id: block.block_id,
        reason_hint: reasonHint ?? undefined,
        user_note: userNote || undefined,
      });
      setAlternatives(r.alternatives);
      setEscalated(r.outcome === "escalation" ? (r.message ?? "Two options left — pick one.") : null);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function accept(idx: number) {
    setBusy(true);
    try {
      await acceptPlan(planId, { alternative_index: idx });
      onAccepted();
      reset();
      onClose();
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  function handleClose() {
    reset();
    onClose();
  }

  return (
    <Sheet open={open} onClose={handleClose} title={block ? `Modify: ${block.kind} at ${fmtTime(block.start)}` : "Modify"}>
      {error && <ErrorBanner title="Could not load alternatives" detail={error} />}

      {alternatives.length === 0 && (
        <>
          <p className="text-sm text-cocoa-700">What&apos;s the issue?</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {REASON_HINTS.map((h) => (
              <Chip
                key={h.id}
                selected={reasonHint === h.id}
                onClick={() => setReasonHint(reasonHint === h.id ? null : h.id)}
              >
                {h.label}
              </Chip>
            ))}
          </div>

          <div className="mt-3">
            <Textarea
              label="Something else…"
              rows={2}
              value={userNote}
              onChange={(e) => setUserNote(e.target.value)}
              placeholder="Free text — the system will treat this as a constraint."
            />
          </div>

          <div className="mt-4 flex justify-end gap-2">
            <Button variant="ghost" onClick={handleClose}>Cancel</Button>
            <Button onClick={fetchAlternatives} disabled={busy}>
              {busy ? "Thinking…" : "Show options"}
            </Button>
          </div>
        </>
      )}

      {alternatives.length > 0 && (
        <div className="space-y-2">
          {escalated && (
            <p className="rounded-2xl border border-brand-200 bg-brand-50 px-3 py-2 text-xs text-brand-900">{escalated}</p>
          )}
          {alternatives.map((alt, i) => {
            const move = alt.moves[0];
            const summary =
              move?.kind === "drop"
                ? "Skip today"
                : move?.new_start && move?.new_end
                  ? `Move to ${fmtTime(move.new_start)} – ${fmtTime(move.new_end)}`
                  : "Adjusted";
            return (
              <button
                key={i}
                onClick={() => accept(i)}
                disabled={busy}
                className="block w-full rounded-2xl border border-cream-300 bg-cream-50 p-3.5 text-left transition-colors hover:border-brand-300 hover:bg-cream-100 disabled:opacity-50"
              >
                <p className="text-sm font-medium text-cocoa-900">{summary}</p>
                <p className="text-xs text-cocoa-700">{alt.tradeoff}</p>
                <p className="mt-0.5 tabular text-xs text-cocoa-500">
                  Projected completion: {pct(alt.projected_completion)}
                </p>
                <ReasonLine>{alt.rationale}</ReasonLine>
              </button>
            );
          })}
          <div className="flex justify-end">
            <Button variant="ghost" size="sm" onClick={() => setAlternatives([])}>
              Back
            </Button>
          </div>
        </div>
      )}
    </Sheet>
  );
}
