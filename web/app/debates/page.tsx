"use client";

import { useState } from "react";
import { Pill } from "../../components/ui/Pill";
import { ErrorBanner, Empty } from "../../components/ui/Empty";
import { useFetch } from "../../lib/hooks";
import { listPlans, getNegotiation } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import type { NegotiationTranscript, NegotiationTurn, PlanSummary } from "../../lib/types";

const AGENT_TONE: Record<NegotiationTurn["agent"], "neutral" | "warn" | "info" | "good" | "bad"> = {
  planner: "info",
  constraint: "warn",
  negotiator: "neutral",
  reflection: "good",
  execution: "neutral",
};

const STATUS_TONE: Record<string, "good" | "warn" | "neutral" | "bad"> = {
  accepted: "good",
  escalated: "warn",
  superseded: "neutral",
  discarded: "bad",
  preview: "neutral",
};

export default function DebatesPage() {
  const { data, error, loading } = useFetch(() => listPlans(), []);
  const [openPlanId, setOpenPlanId] = useState<string | null>(null);

  if (loading) return <p className="text-sm text-cocoa-500">Loading debates…</p>;
  if (error) {
    return (
      <ErrorBanner
        title="Couldn't load debates"
        detail={error instanceof AroApiError ? error.body.detail ?? error.body.title : String(error)}
      />
    );
  }
  if (!data || data.items.length === 0) {
    return (
      <div className="space-y-4">
        <div className="space-y-1">
          <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">Debates</p>
          <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">Behind the plan</h1>
        </div>
        <Empty
          title="No debates yet"
          hint="Plans appear here once the agents have run. Check back after your first planning cycle."
        />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">Debates</p>
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">Behind the plan</h1>
        <p className="text-xs text-cocoa-500">
          Last {data.items.length} plans. Tap to read the agent debate.
        </p>
      </div>

      <ul className="space-y-2">
        {data.items.map((p) => (
          <li key={p.plan_id}>
            <PlanRow
              plan={p}
              open={openPlanId === p.plan_id}
              onToggle={() => setOpenPlanId(openPlanId === p.plan_id ? null : p.plan_id)}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}

function PlanRow({
  plan, open, onToggle,
}: {
  plan: PlanSummary;
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <div className="overflow-hidden rounded-2xl border border-cream-300 bg-cream-50">
      <button onClick={onToggle} className="flex w-full items-center gap-2 p-3.5 text-left transition-colors hover:bg-cream-100">
        <div className="min-w-0 flex-1">
          <p className="tabular text-sm font-medium text-cocoa-900">{plan.plan_date}</p>
          <p className="tabular text-xs text-cocoa-500">
            {plan.iterations} iter · {plan.turn_count} turns
          </p>
        </div>
        <Pill tone={STATUS_TONE[plan.status] ?? "neutral"}>{plan.status}</Pill>
        <span className="text-cocoa-400">{open ? "▾" : "▸"}</span>
      </button>
      {open && (
        <div className="border-t border-cream-300 p-3.5">
          <Transcript planId={plan.plan_id} />
        </div>
      )}
    </div>
  );
}

function Transcript({ planId }: { planId: string }) {
  const { data, error, loading } = useFetch(() => getNegotiation(planId), [planId]);

  if (loading) return <p className="text-xs text-cocoa-500">Loading transcript…</p>;
  if (error) {
    return (
      <ErrorBanner
        title="Couldn't load transcript"
        detail={error instanceof AroApiError ? error.body.detail ?? error.body.title : String(error)}
      />
    );
  }
  if (!data || data.turns.length === 0) {
    return <p className="text-xs text-cocoa-500">No turns recorded for this plan.</p>;
  }
  return <TranscriptView t={data} />;
}

function TranscriptView({ t }: { t: NegotiationTranscript }) {
  return (
    <ol className="relative space-y-2 border-l-2 border-cream-300 pl-4">
      {t.turns.map((turn, i) => (
        <li key={i} className="relative">
          <span
            aria-hidden
            className="absolute -left-[1.36rem] top-3 h-2.5 w-2.5 rounded-full border-2 border-cream-50 bg-brand-300"
          />
          <TurnRow turn={turn} />
        </li>
      ))}
    </ol>
  );
}

function TurnRow({ turn }: { turn: NegotiationTurn }) {
  const [showRaw, setShowRaw] = useState(false);
  const summary = summarizeTurn(turn);
  return (
    <div className="rounded-2xl bg-cream-100 p-3 shadow-sm shadow-brand-900/[0.03]">
      <div className="flex items-center gap-2">
        <span className="tabular text-[10px] text-cocoa-400">#{turn.turn}</span>
        <Pill tone={AGENT_TONE[turn.agent] ?? "neutral"}>{turn.agent}</Pill>
        {turn.status && <span className="text-[10px] capitalize text-cocoa-500">{turn.status}</span>}
      </div>
      {summary && <p className="mt-1.5 text-xs text-cocoa-700">{summary}</p>}
      {turn.notes && <p className="mt-0.5 text-xs italic text-cocoa-500">{turn.notes}</p>}
      <button
        onClick={() => setShowRaw((v) => !v)}
        className="mt-1.5 text-[10px] uppercase tracking-wider text-cocoa-400 transition-colors hover:text-cocoa-700"
      >
        {showRaw ? "Hide raw output" : "Show raw output"}
      </button>
      {showRaw && (
        <pre className="mt-1 max-h-64 overflow-auto rounded-xl bg-cocoa-900 p-2.5 text-[10px] leading-relaxed text-cream-50">
{JSON.stringify((turn as unknown as { output?: unknown }).output ?? turn, null, 2)}
        </pre>
      )}
    </div>
  );
}

function summarizeTurn(turn: NegotiationTurn): string | null {
  const out = (turn.output ?? {}) as Record<string, unknown>;
  const v = pickArray(turn.violations) ?? pickArray(out.violations);
  const p = pickArray(turn.proposals) ?? pickArray(out.proposals);
  const status = turn.status ?? (typeof out.status === "string" ? (out.status as string) : null);
  const parts: string[] = [];
  if (v && v.length > 0) parts.push(`${v.length} violation${v.length === 1 ? "" : "s"}`);
  if (p && p.length > 0) parts.push(`${p.length} proposal${p.length === 1 ? "" : "s"}`);
  if (status && parts.length === 0) parts.push(status);
  return parts.length > 0 ? parts.join(" · ") : null;
}

function pickArray(v: unknown): unknown[] | null {
  return Array.isArray(v) ? v : null;
}
