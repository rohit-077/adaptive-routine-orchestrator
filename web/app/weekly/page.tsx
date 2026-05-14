"use client";

import { useState } from "react";
import { Card, CardTitle } from "../../components/ui/Card";
import { Pill } from "../../components/ui/Pill";
import { Button } from "../../components/ui/Button";
import { ErrorBanner, Empty } from "../../components/ui/Empty";
import { useFetch } from "../../lib/hooks";
import { getWeeklyReview, setStrategy } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import { pct } from "../../lib/format";
import type { Strategy, WeeklyReview } from "../../lib/types";

const STRATEGY_COPY: Record<Strategy, { label: string; sub: string }> = {
  push: { label: "Push harder", sub: "Tighter targets. Expect more friction." },
  consistent: { label: "Stay consistent", sub: "Same difficulty. Reinforce streaks." },
  reduce: { label: "Reduce load", sub: "Lower targets while you recover." },
};

export default function WeeklyPage() {
  const { data, error, loading, refresh } = useFetch(getWeeklyReview, []);

  if (loading) return <p className="text-sm text-cocoa-500">Loading weekly review…</p>;
  if (error) {
    if (error instanceof AroApiError && error.status === 404) {
      return (
        <Empty
          title="No review yet"
          hint="Reviews generate Sunday evenings after you've reflected through the week."
        />
      );
    }
    return (
      <ErrorBanner
        title="Couldn't load weekly review"
        detail={error instanceof AroApiError ? error.body.detail ?? error.body.title : String(error)}
      />
    );
  }
  if (!data) return null;

  return <WeeklyReviewView review={data} onPicked={refresh} />;
}

function WeeklyReviewView({ review, onPicked }: { review: WeeklyReview; onPicked: () => void }) {
  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">Weekly review</p>
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">This week</h1>
        <p className="tabular text-xs text-cocoa-500">{review.week}</p>
      </div>

      <Card>
        <CardTitle>Adherence</CardTitle>
        <div className="mt-4 flex items-center gap-5">
          <AdherenceRing value={review.metrics.adherence} />
          <div className="min-w-0 flex-1">
            {Object.keys(review.metrics.domain_trends).length > 0 ? (
              <ul className="space-y-1">
                {Object.entries(review.metrics.domain_trends).map(([domain, trend]) => (
                  <li key={domain} className="flex items-center justify-between text-sm">
                    <span className="capitalize text-cocoa-700">{domain}</span>
                    <span className={`tabular ${trendTone(String(trend))}`}>{trend}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-cocoa-500">No domain trends yet.</p>
            )}
          </div>
        </div>
      </Card>

      <PenaltyCard review={review} />

      <Card>
        <CardTitle>Key patterns</CardTitle>
        {review.key_patterns.length === 0 ? (
          <p className="mt-2 text-sm text-cocoa-700">No clear patterns yet.</p>
        ) : (
          <ul className="mt-2 space-y-1.5 text-sm text-cocoa-900">
            {review.key_patterns.map((p, i) => (
              <li key={i} className="flex gap-2">
                <span className="text-brand-400">•</span>
                <span>{p}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <StrategyPicker
        week={review.week}
        options={review.strategy_options}
        onPicked={onPicked}
      />
    </div>
  );
}

function AdherenceRing({ value }: { value: number }) {
  const size = 96;
  const stroke = 9;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(1, value));
  const dash = c * clamped;
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="rgb(240 227 197)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="rgb(138 54 24)"
          strokeWidth={stroke}
          strokeDasharray={`${dash} ${c}`}
          strokeLinecap="round"
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center">
        <span className="tabular text-2xl font-semibold tracking-tight text-cocoa-900">
          {pct(value)}
        </span>
      </div>
    </div>
  );
}

function PenaltyCard({ review }: { review: WeeklyReview }) {
  const ps = review.penalty_summary;
  const byDomain = Object.entries(ps.by_domain).sort((a, b) => (b[1] as number) - (a[1] as number));
  const max = byDomain.length > 0 ? Math.max(...byDomain.map(([, v]) => v as number)) : 0;

  return (
    <Card>
      <CardTitle>What cost you the most</CardTitle>
      <div className="mt-2 flex items-baseline justify-between">
        <span className="text-xs text-cocoa-500">Net penalty</span>
        <span className="tabular text-lg font-semibold text-cocoa-900">{ps.net_penalty_total.toFixed(1)}</span>
      </div>
      {ps.rewards_total > 0 && (
        <div className="flex items-baseline justify-between">
          <span className="text-xs text-cocoa-500">Rewards</span>
          <span className="tabular text-sm text-sage-700">+{ps.rewards_total.toFixed(1)}</span>
        </div>
      )}

      {byDomain.length > 0 && (
        <ul className="mt-3 space-y-2">
          {byDomain.map(([domain, val]) => {
            const v = val as number;
            const w = max > 0 ? Math.max(6, Math.round((v / max) * 100)) : 0;
            return (
              <li key={domain}>
                <div className="flex items-baseline justify-between text-xs">
                  <span className="capitalize text-cocoa-700">{domain}</span>
                  <span className="tabular text-cocoa-700">{v.toFixed(1)}</span>
                </div>
                <div className="mt-0.5 h-1.5 rounded-full bg-cream-200">
                  <div
                    className="h-1.5 rounded-full bg-gradient-to-r from-brand-500 to-brand-700"
                    style={{ width: `${w}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {ps.top_violations.length > 0 && (
        <div className="mt-3 border-t border-cream-300 pt-3">
          <p className="text-xs font-medium uppercase tracking-wider text-brand-700">Top violations</p>
          <ul className="mt-1.5 space-y-1 text-xs text-cocoa-700">
            {ps.top_violations.map((v) => (
              <li key={v.rule_id} className="flex items-center justify-between">
                <span className="font-mono">{v.rule_id}</span>
                <span className="tabular">{v.count}× · sev {v.avg_severity.toFixed(2)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {ps.difficulty_changes.length > 0 && (
        <div className="mt-3 border-t border-cream-300 pt-3">
          <p className="text-xs font-medium uppercase tracking-wider text-brand-700">Difficulty changes</p>
          <ul className="mt-1.5 space-y-1 text-xs">
            {ps.difficulty_changes.map((d, i) => (
              <li key={i} className="flex items-center gap-2">
                <span className="capitalize text-cocoa-700">{d.domain}</span>
                <Pill tone="neutral">{d.from}</Pill>
                <span className="text-cocoa-400">→</span>
                <Pill tone={d.to === "hard" ? "warn" : d.to === "easy" ? "info" : "neutral"}>{d.to}</Pill>
                <span className="ml-auto tabular text-cocoa-500">{d.on}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

function StrategyPicker({
  week, options, onPicked,
}: {
  week: string;
  options: Strategy[];
  onPicked: () => void;
}) {
  const [selected, setSelected] = useState<Strategy | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState<Strategy | null>(null);

  async function pick(s: Strategy) {
    setBusy(true);
    setError(null);
    try {
      await setStrategy(week, s);
      setConfirmed(s);
      onPicked();
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardTitle>Next week strategy</CardTitle>
      <p className="mt-1 text-xs text-cocoa-500">Becomes a prior on next week&apos;s planning.</p>

      {error && (
        <div className="mt-2">
          <ErrorBanner title="Couldn't save strategy" detail={error} />
        </div>
      )}

      <div className="mt-3 space-y-2">
        {options.map((s) => {
          const copy = STRATEGY_COPY[s];
          const isSelected = selected === s;
          const isConfirmed = confirmed === s;
          return (
            <button
              key={s}
              onClick={() => setSelected(s)}
              disabled={busy}
              className={`block w-full rounded-2xl border p-3.5 text-left transition-colors ${
                isConfirmed
                  ? "border-sage-300 bg-sage-50"
                  : isSelected
                    ? "border-brand-700 bg-brand-50"
                    : "border-cream-300 bg-cream-50 hover:border-taupe-300"
              }`}
            >
              <div className="flex items-center justify-between">
                <p className="text-sm font-medium text-cocoa-900">{copy.label}</p>
                {isConfirmed && <Pill tone="good">picked</Pill>}
              </div>
              <p className="text-xs text-cocoa-700">{copy.sub}</p>
            </button>
          );
        })}
      </div>

      <div className="mt-3 flex justify-end">
        <Button
          onClick={() => selected && pick(selected)}
          disabled={!selected || busy || selected === confirmed}
        >
          {busy ? "Saving…" : confirmed && selected === confirmed ? "Saved" : "Lock in"}
        </Button>
      </div>
    </Card>
  );
}

function trendTone(t: string): string {
  if (t.startsWith("+")) return "text-sage-700 font-medium";
  if (t.startsWith("-")) return "text-brand-700 font-medium";
  return "text-cocoa-500";
}
