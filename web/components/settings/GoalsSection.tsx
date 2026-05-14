"use client";

import { useState } from "react";
import { Card, CardTitle } from "../ui/Card";
import { Pill } from "../ui/Pill";
import { Button } from "../ui/Button";
import { ErrorBanner } from "../ui/Empty";
import { useFetch } from "../../lib/hooks";
import { listGoals, createGoal, patchGoal, deleteGoal } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import type { Domain, Goal } from "../../lib/types";

const DOMAINS: Domain[] = ["fitness", "diet", "learning", "sleep", "career", "mental"];

export function GoalsSection({ userDomains }: { userDomains: Domain[] }) {
  const { data, error, loading, refresh } = useFetch(listGoals, []);
  const [draft, setDraft] = useState("");
  const [draftDomain, setDraftDomain] = useState<Domain>(userDomains[0] ?? "fitness");
  const [busy, setBusy] = useState(false);
  const [opError, setOpError] = useState<string | null>(null);

  const goalsByDomain = (data ?? []).reduce<Partial<Record<Domain, Goal[]>>>((acc, g) => {
    (acc[g.domain] ??= []).push(g);
    return acc;
  }, {});

  async function add() {
    if (!draft.trim()) return;
    setBusy(true);
    setOpError(null);
    try {
      await createGoal({ domain: draftDomain, text: draft.trim(), active: true });
      setDraft("");
      refresh();
    } catch (e) {
      setOpError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function toggle(g: Goal) {
    setBusy(true);
    try {
      await patchGoal(g.goal_id, { active: !g.active });
      refresh();
    } finally {
      setBusy(false);
    }
  }

  async function remove(g: Goal) {
    setBusy(true);
    try {
      await deleteGoal(g.goal_id);
      refresh();
    } finally {
      setBusy(false);
    }
  }

  const showDomains = userDomains.length > 0 ? userDomains : DOMAINS;

  return (
    <Card>
      <CardTitle>Goals</CardTitle>
      {error && <ErrorBanner title="Couldn't load goals" detail={String(error)} />}
      {opError && <ErrorBanner title="Operation failed" detail={opError} />}

      <div className="mt-3 flex gap-2">
        <select
          value={draftDomain}
          onChange={(e) => setDraftDomain(e.target.value as Domain)}
          className="rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-xs text-cocoa-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        >
          {showDomains.map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="e.g. Run a 5k by July"
          className="flex-1 rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        />
        <Button size="sm" onClick={add} disabled={busy || !draft.trim()}>Add</Button>
      </div>

      <div className="mt-3 space-y-3">
        {loading && <p className="text-xs text-cocoa-500">Loading…</p>}
        {showDomains.map((d) => {
          const goals = goalsByDomain[d] ?? [];
          if (goals.length === 0) return null;
          return (
            <div key={d}>
              <p className="text-[10px] font-medium uppercase tracking-wider text-brand-700">{d}</p>
              <ul className="mt-1 space-y-1">
                {goals.map((g) => (
                  <li key={g.goal_id} className="flex items-center gap-2 rounded-xl border border-cream-300 bg-cream-100 px-3 py-1.5">
                    <span className={`flex-1 text-sm ${g.active ? "text-cocoa-900" : "text-cocoa-400 line-through"}`}>{g.text}</span>
                    {!g.active && <Pill tone="neutral">paused</Pill>}
                    <button
                      onClick={() => toggle(g)}
                      disabled={busy}
                      className="text-[10px] uppercase tracking-wider text-cocoa-500 transition-colors hover:text-cocoa-900"
                    >
                      {g.active ? "Pause" : "Resume"}
                    </button>
                    <button
                      onClick={() => remove(g)}
                      disabled={busy}
                      className="text-[10px] uppercase tracking-wider text-brand-700 transition-colors hover:text-brand-900"
                    >
                      Delete
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
        {!loading && (data ?? []).length === 0 && (
          <p className="text-xs text-cocoa-500">No goals yet. Add one above.</p>
        )}
      </div>
    </Card>
  );
}
