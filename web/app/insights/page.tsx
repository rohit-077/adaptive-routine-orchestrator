"use client";

import { useEffect, useState } from "react";
import { Sparkles, TrendingUp, History } from "lucide-react";
import { Card } from "../../components/ui/Card";
import { Pill } from "../../components/ui/Pill";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Toggle";
import { ErrorBanner, Empty } from "../../components/ui/Empty";
import { useFetch } from "../../lib/hooks";
import {
  getLatestInsight,
  listInsights,
  getPatterns,
} from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import type { Domain, Insight, Pattern } from "../../lib/types";

const DOMAIN_FILTERS: Array<{ id: Domain | "all"; label: string }> = [
  { id: "all", label: "All" },
  { id: "fitness", label: "Fitness" },
  { id: "diet", label: "Diet" },
  { id: "learning", label: "Learning" },
  { id: "sleep", label: "Sleep" },
  { id: "career", label: "Career" },
  { id: "mental", label: "Mental" },
];

export default function InsightsPage() {
  const { data: latest, error: latestErr, loading: latestLoading } = useFetch(getLatestInsight, []);
  const [domain, setDomain] = useState<Domain | "all">("all");

  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">Insights</p>
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">What we&apos;re learning</h1>
      </div>

      <Section icon={<Sparkles size={14} aria-hidden />} title="Latest">
        {latestLoading && <p className="text-sm text-cocoa-500">Loading…</p>}
        {latestErr && !isNotFound(latestErr) && (
          <ErrorBanner title="Couldn't load latest insight" detail={readMsg(latestErr)} />
        )}
        {!latestLoading && (latest ? <InsightCard insight={latest} /> : isNotFound(latestErr) && (
          <Empty title="No insight yet" hint="Submit a reflection to generate your first insight." />
        ))}
      </Section>

      <Section icon={<TrendingUp size={14} aria-hidden />} title="Patterns">
        <div className="mb-3 flex flex-wrap gap-1.5">
          {DOMAIN_FILTERS.map((f) => (
            <Chip key={f.id} selected={domain === f.id} onClick={() => setDomain(f.id)}>
              {f.label}
            </Chip>
          ))}
        </div>
        <PatternsList domain={domain} />
      </Section>

      <Section icon={<History size={14} aria-hidden />} title="Recent">
        <InsightFeed />
      </Section>
    </div>
  );
}

function Section({
  icon, title, children,
}: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-brand-700">
        <span aria-hidden>{icon}</span>
        {title}
      </h2>
      {children}
    </section>
  );
}

function InsightCard({ insight }: { insight: Insight }) {
  return (
    <Card>
      <div className="flex items-center gap-2">
        <Pill tone="info">insight</Pill>
        {insight.domain && (
          <span className="text-xs text-cocoa-500 capitalize">{insight.domain}</span>
        )}
        <span className="ml-auto text-[10px] text-cocoa-400 tabular">
          {fmtDate(insight.created_at)}
        </span>
      </div>
      <p className="mt-2 text-sm leading-relaxed text-cocoa-900">{insight.text}</p>
      {insight.suggestion && (
        <p className="mt-1.5 text-sm text-cocoa-700">
          <span className="font-medium text-cocoa-900">→ </span>
          {insight.suggestion}
        </p>
      )}
    </Card>
  );
}

function PatternsList({ domain }: { domain: Domain | "all" }) {
  const fetcher = () => getPatterns(domain === "all" ? undefined : domain);
  const { data, error, loading } = useFetch(fetcher, [domain]);

  if (loading) return <p className="text-sm text-cocoa-500">Loading patterns…</p>;
  if (error) return <ErrorBanner title="Couldn't load patterns" detail={readMsg(error)} />;
  if (!data) return null;

  if (data.cold_start || data.items.length === 0) {
    return (
      <Card>
        <p className="text-sm text-cocoa-700">
          {data.cold_start
            ? "Still learning your patterns — log a few more days to see them here."
            : "No patterns detected yet for this domain."}
        </p>
      </Card>
    );
  }

  return (
    <ul className="space-y-2">
      {data.items.map((p) => (
        <li key={p.pattern_id}>
          <PatternRow pattern={p} />
        </li>
      ))}
    </ul>
  );
}

function PatternRow({ pattern }: { pattern: Pattern }) {
  return (
    <div className="rounded-2xl border border-cream-300 bg-cream-50 p-3.5 shadow-sm shadow-brand-900/[0.04]">
      <div className="flex items-center gap-2">
        <Pill tone="neutral">{pattern.domain}</Pill>
        <span className="text-[10px] text-cocoa-400 tabular">
          {Math.round(pattern.confidence * 100)}% · {pattern.evidence_count} obs
        </span>
        <span className="ml-auto text-[10px] text-cocoa-400 capitalize">{pattern.status}</span>
      </div>
      <p className="mt-1.5 text-sm leading-relaxed text-cocoa-900">{pattern.text}</p>
    </div>
  );
}

function InsightFeed() {
  const [items, setItems] = useState<Insight[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load(reset = false) {
    setLoading(true);
    setError(null);
    try {
      const r = await listInsights(reset ? undefined : cursor ?? undefined);
      setItems((prev) => (reset ? r.items : [...prev, ...r.items]));
      setCursor(r.next_cursor ?? null);
      if (!r.next_cursor) setDone(true);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (error) return <ErrorBanner title="Couldn't load insights" detail={error} />;
  if (!loading && items.length === 0)
    return <Empty title="No insights yet" hint="They'll appear after your reflections." />;

  return (
    <div className="space-y-2">
      {items.map((i) => (
        <InsightCard key={i.id} insight={i} />
      ))}
      {!done && (
        <div className="flex justify-center pt-1">
          <Button variant="ghost" size="sm" onClick={() => load(false)} disabled={loading}>
            {loading ? "Loading…" : "Load more"}
          </Button>
        </div>
      )}
    </div>
  );
}

function isNotFound(err: unknown) {
  return err instanceof AroApiError && err.status === 404;
}

function readMsg(err: unknown) {
  if (err instanceof AroApiError) return err.body.detail ?? err.body.title;
  return err instanceof Error ? err.message : String(err);
}

function fmtDate(iso: string) {
  try {
    const d = new Date(iso);
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  } catch {
    return iso;
  }
}

