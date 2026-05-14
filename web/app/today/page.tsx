"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { Sparkles, Pause, ArrowRight } from "lucide-react";
import { Card, CardTitle } from "../../components/ui/Card";
import { ErrorBanner, Empty } from "../../components/ui/Empty";
import { Pill } from "../../components/ui/Pill";
import { Button } from "../../components/ui/Button";
import { DecisionsSection } from "../../components/today/DecisionsSection";
import { BlockRow } from "../../components/today/BlockRow";
import { ModifySheet } from "../../components/today/ModifySheet";
import { PostureCard } from "../../components/today/PostureCard";
import { PressureBanner } from "../../components/today/PressureBanner";
import { useFetch } from "../../lib/hooks";
import { getToday, generatePlan, getPlan, listPlans } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import { fmtDate, relativeDay, tomorrowIso } from "../../lib/format";
import type { PlanBlock, PlanToday } from "../../lib/types";

export default function TodayPage() {
  const router = useRouter();
  const search = useSearchParams();
  const generating = search.get("generating");

  const { data: todayPlan, error, loading, refresh } = useFetch(getToday, []);
  const [modifyTarget, setModifyTarget] = useState<PlanBlock | null>(null);
  const [genPlan, setGenPlan] = useState<PlanToday | null>(null);
  const [genLoading, setGenLoading] = useState(false);
  const [genError, setGenError] = useState<string | null>(null);

  // After end-of-day reflection, the reflect page redirects here with
  // ?generating=tomorrow. Kick off plan generation for tomorrow, show a
  // loader, then display the freshly generated plan on this page.
  useEffect(() => {
    if (generating !== "tomorrow" || genPlan || genLoading) return;
    setGenLoading(true);
    setGenError(null);
    (async () => {
      try {
        const tomorrow = tomorrowIso();
        // Reuse tomorrow's plan if one already exists — avoid wasting LLM
        // tokens and creating duplicates when the user revisits the loop.
        let planId: string | null = null;
        try {
          const existing = await listPlans({ since: tomorrow, until: tomorrow });
          const accepted = (existing.items ?? [])
            .filter((p) => p.plan_date === tomorrow
              && (p.status === "accepted" || p.status === "preview"))
            .sort((a, b) => (b.accepted_at ?? "").localeCompare(a.accepted_at ?? ""))[0];
          if (accepted) planId = accepted.plan_id;
        } catch {
          // List failure is non-fatal — fall through to generate.
        }
        if (!planId) {
          const meta = await generatePlan({ horizon: "day", date: tomorrow });
          planId = (meta as { plan_id?: string | null }).plan_id ?? null;
        }
        if (!planId) {
          setGenError("Planner returned no plan id.");
          return;
        }
        const full = await getPlan(planId);
        const shaped: PlanToday = {
          plan_id: full.plan_id,
          horizon: "day",
          date: full.plan_date,
          blocks: (full.blocks as PlanBlock[]) ?? [],
          decisions: (full.decisions as PlanToday["decisions"]) ?? [],
          tip_of_the_day: null,
          weekly_pressure: {},
          dynamic_state: null,
          paused: false,
          supersedes: full.supersedes ?? null,
        };
        setGenPlan(shaped);
        router.replace("/today");
      } catch (e) {
        setGenError(
          e instanceof AroApiError ? `${e.body.title}: ${e.body.detail ?? ""}` : String(e),
        );
      } finally {
        setGenLoading(false);
      }
    })();
  }, [generating, genPlan, genLoading, router]);

  if (genLoading) {
    return (
      <Card>
        <div className="flex items-center gap-3">
          <span
            className="inline-block h-6 w-6 animate-spin rounded-full border-2 border-cream-300 border-t-brand-700"
            aria-label="loading"
          />
          <div>
            <CardTitle>Curating tomorrow&apos;s plan</CardTitle>
            <p className="mt-1 text-sm text-cocoa-700">
              We&apos;re folding today&apos;s reflection into tomorrow&apos;s schedule. This usually takes
              20–60 seconds.
            </p>
          </div>
        </div>
      </Card>
    );
  }

  if (genError) {
    return (
      <ErrorBanner title="Couldn't generate tomorrow's plan" detail={genError} />
    );
  }

  if (loading) return <p className="text-sm text-cocoa-500">Loading today&apos;s plan…</p>;

  if (error && !genPlan) {
    const e = error as AroApiError;
    if (e.status === 409) {
      return (
        <Card>
          <CardTitle>Welcome to ARO</CardTitle>
          <p className="mt-2 text-sm text-cocoa-700">
            Let&apos;s set up your first plan. Takes about a minute.
          </p>
          <div className="mt-4">
            <Link href="/onboarding"><Button>Start onboarding</Button></Link>
          </div>
        </Card>
      );
    }
    return <ErrorBanner title="Couldn't load today's plan" detail={e.detail ?? e.message} />;
  }

  // Prefer freshly-generated plan if present (post-reflection flow); otherwise
  // fall back to today's accepted plan.
  const plan = genPlan ?? todayPlan;
  if (!plan) return <Empty title="No plan yet" hint="Once you finish onboarding, your first day will appear here." />;

  const dateLabel = relativeDay(plan.date);
  const pending = plan.blocks.filter((b) => b.status === "pending").length;
  const total = plan.blocks.length;
  return (
    <div className="space-y-5">
      <section className="space-y-1">
        <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">
          {dateLabel ?? fmtDate(plan.date)}
        </p>
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">
          {greeting(plan.date)}
        </h1>
        <p className="text-sm text-cocoa-500">
          {total === 0
            ? "No blocks scheduled."
            : pending === 0
              ? "Everything’s logged. Nice work."
              : `${pending} of ${total} ${pending === 1 ? "block" : "blocks"} still to go.`}
        </p>
        {genPlan && (
          <p className="inline-flex items-center gap-1.5 rounded-full bg-sage-100 px-2.5 py-1 text-[11px] font-medium text-sage-700">
            <Sparkles size={12} aria-hidden /> Freshly generated from today&apos;s reflection
          </p>
        )}
      </section>

      {plan.paused && (
        <div className="flex items-start gap-3 rounded-2xl border border-cream-300 bg-cream-50 p-3.5 text-sm">
          <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-cream-200 text-cocoa-700">
            <Pause size={14} aria-hidden />
          </span>
          <div>
            <p className="font-medium text-cocoa-900">Paused</p>
            <p className="text-xs text-cocoa-500">Scoring suspended. Streaks freeze. Pushes off.</p>
          </div>
        </div>
      )}

      <PressureBanner pressure={plan.weekly_pressure} />

      <DecisionsSection decisions={plan.decisions} />

      <Card>
        <CardTitle>{dateLabel ? `${dateLabel}’s plan` : "Plan"}</CardTitle>
        {plan.blocks.length === 0 ? (
          <p className="mt-2 text-sm text-cocoa-500">Nothing scheduled.</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {plan.blocks.map((b) => (
              <li key={b.block_id}>
                <BlockRow
                  block={b}
                  onModify={setModifyTarget}
                  onChanged={refresh}
                />
              </li>
            ))}
          </ul>
        )}
      </Card>

      {plan.dynamic_state && <PostureCard state={plan.dynamic_state} />}

      {plan.tip_of_the_day && (
        <Card className="bg-gradient-to-br from-brand-50 to-cream-50 border-brand-200/70">
          <div className="flex items-center gap-2">
            <Pill tone="warn">tip</Pill>
            <span className="text-xs text-cocoa-500 capitalize">{plan.tip_of_the_day.domain}</span>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-cocoa-900">{plan.tip_of_the_day.text}</p>
        </Card>
      )}

      <div className="flex justify-center pt-1">
        <Link
          href="/reflect"
          className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-medium text-brand-700 transition-colors hover:bg-brand-100"
        >
          End-of-day reflection
          <ArrowRight size={12} aria-hidden />
        </Link>
      </div>

      <ModifySheet
        open={!!modifyTarget}
        planId={plan.plan_id}
        block={modifyTarget}
        onClose={() => setModifyTarget(null)}
        onAccepted={refresh}
      />
    </div>
  );
}

function greeting(dateIso: string): string {
  const isToday = dateIso === new Date().toISOString().slice(0, 10);
  if (!isToday) return "Your plan";
  const hr = new Date().getHours();
  if (hr < 12) return "Good morning";
  if (hr < 18) return "Good afternoon";
  return "Good evening";
}
