"use client";

import { useState } from "react";
import { Card, CardTitle } from "../ui/Card";
import { Pill } from "../ui/Pill";
import { Button } from "../ui/Button";
import { ErrorBanner } from "../ui/Empty";
import { useFetch } from "../../lib/hooks";
import { listConstraints, createConstraint, deleteConstraint } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import type { Constraint } from "../../lib/types";

const KIND_OPTIONS = [
  "no_workout_window",
  "fixed_meal_time",
  "no_eat_after",
  "no_screen_after",
  "study_block",
  "other",
];

export function ConstraintsSection() {
  const { data, error, loading, refresh } = useFetch(listConstraints, []);
  const [kind, setKind] = useState<string>("no_workout_window");
  const [valueText, setValueText] = useState("");
  const [hard, setHard] = useState(false);
  const [busy, setBusy] = useState(false);
  const [opError, setOpError] = useState<string | null>(null);

  async function add() {
    if (!valueText.trim()) return;
    setBusy(true);
    setOpError(null);
    let parsed: unknown = valueText.trim();
    try {
      const j = JSON.parse(valueText);
      parsed = j;
    } catch {
      // Treat as plain string when not valid JSON.
    }
    try {
      await createConstraint({ kind, value: parsed, hard, confirmed_hard: hard });
      setValueText("");
      setHard(false);
      refresh();
    } catch (e) {
      setOpError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove(c: Constraint) {
    setBusy(true);
    try {
      await deleteConstraint(c.constraint_id);
      refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Constraints</CardTitle>
      <p className="text-xs text-cocoa-500">Hard constraints override scheduling. Soft are preferences.</p>
      {error && <ErrorBanner title="Couldn't load constraints" detail={String(error)} />}
      {opError && <ErrorBanner title="Operation failed" detail={opError} />}

      <div className="mt-3 grid grid-cols-1 gap-2">
        <select
          value={kind}
          onChange={(e) => setKind(e.target.value)}
          className="rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        >
          {KIND_OPTIONS.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <input
          value={valueText}
          onChange={(e) => setValueText(e.target.value)}
          placeholder='e.g. {"after":"21:00"} or "no protein shakes"'
          className="rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        />
        <label className="flex items-center gap-2 text-xs text-cocoa-700">
          <input type="checkbox" checked={hard} onChange={(e) => setHard(e.target.checked)} className="accent-brand-700" />
          Hard constraint (overrides scheduling)
        </label>
        <div className="flex justify-end">
          <Button size="sm" onClick={add} disabled={busy || !valueText.trim()}>Add</Button>
        </div>
      </div>

      <ul className="mt-3 space-y-1.5">
        {loading && <li className="text-xs text-cocoa-500">Loading…</li>}
        {(data ?? []).map((c) => (
          <li key={c.constraint_id} className="flex items-start gap-2 rounded-xl border border-cream-300 bg-cream-100 px-3 py-1.5">
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-xs font-mono text-cocoa-900">{c.kind}</span>
                {c.hard ? <Pill tone="warn">hard</Pill> : <Pill tone="neutral">soft</Pill>}
                <span className="text-[10px] text-cocoa-400">{c.source}</span>
              </div>
              <p className="mt-0.5 break-words text-xs text-cocoa-700">
                {typeof c.value === "string" ? c.value : JSON.stringify(c.value)}
              </p>
            </div>
            <button
              onClick={() => remove(c)}
              disabled={busy}
              className="text-[10px] uppercase tracking-wider text-brand-700 transition-colors hover:text-brand-900"
            >
              Delete
            </button>
          </li>
        ))}
        {!loading && (data ?? []).length === 0 && (
          <li className="text-xs text-cocoa-500">No constraints yet.</li>
        )}
      </ul>
    </Card>
  );
}
