"use client";

import { useState } from "react";
import { Card, CardTitle } from "../ui/Card";
import { Button } from "../ui/Button";
import { ErrorBanner } from "../ui/Empty";
import { useFetch } from "../../lib/hooks";
import { listMetrics, createMetric } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import { todayIso } from "../../lib/format";

export function MetricsSection() {
  const { data, error, loading, refresh } = useFetch(() => listMetrics(20), []);
  const [date, setDate] = useState(todayIso());
  const [bw, setBw] = useState("");
  const [cal, setCal] = useState("");
  const [busy, setBusy] = useState(false);
  const [opError, setOpError] = useState<string | null>(null);

  async function add() {
    setBusy(true);
    setOpError(null);
    const body: Parameters<typeof createMetric>[0] = { effective_date: date };
    if (bw) body.bodyweight_kg = parseFloat(bw);
    if (cal) body.calorie_target = parseInt(cal, 10);
    if (!body.bodyweight_kg && !body.calorie_target) {
      setOpError("Enter at least one of bodyweight or calorie target.");
      setBusy(false);
      return;
    }
    try {
      await createMetric(body);
      setBw(""); setCal("");
      refresh();
    } catch (e) {
      setOpError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Metrics</CardTitle>
      <p className="text-xs text-cocoa-500">Bodyweight + calorie target time series.</p>
      {error && <ErrorBanner title="Couldn't load metrics" detail={String(error)} />}
      {opError && <ErrorBanner title="Operation failed" detail={opError} />}

      <div className="mt-3 grid grid-cols-3 gap-2">
        <input
          type="date"
          value={date}
          onChange={(e) => setDate(e.target.value)}
          className="tabular rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-xs text-cocoa-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        />
        <input
          type="number"
          step="0.1"
          value={bw}
          onChange={(e) => setBw(e.target.value)}
          placeholder="kg"
          className="tabular rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        />
        <input
          type="number"
          value={cal}
          onChange={(e) => setCal(e.target.value)}
          placeholder="kcal"
          className="tabular rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
        />
      </div>
      <div className="mt-2 flex justify-end">
        <Button size="sm" onClick={add} disabled={busy}>Add</Button>
      </div>

      <ul className="mt-3 space-y-1">
        {loading && <li className="text-xs text-cocoa-500">Loading…</li>}
        {(data ?? []).map((m) => (
          <li key={m.metric_id} className="flex items-center justify-between rounded-xl border border-cream-300 bg-cream-100 px-3 py-1.5 text-xs">
            <span className="tabular text-cocoa-500">{m.effective_date}</span>
            <span className="tabular text-cocoa-900">
              {m.bodyweight_kg ? `${m.bodyweight_kg} kg` : ""}
              {m.bodyweight_kg && m.calorie_target ? " · " : ""}
              {m.calorie_target ? `${m.calorie_target} kcal` : ""}
            </span>
          </li>
        ))}
        {!loading && (data ?? []).length === 0 && (
          <li className="text-xs text-cocoa-500">No metrics yet.</li>
        )}
      </ul>
    </Card>
  );
}
