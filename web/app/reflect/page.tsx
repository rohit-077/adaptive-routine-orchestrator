"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Card, CardTitle } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Pill } from "../../components/ui/Pill";
import { Chip } from "../../components/ui/Toggle";
import { Input, Textarea } from "../../components/ui/Input";
import { Score } from "../../components/ui/Score";
import { ErrorBanner } from "../../components/ui/Empty";
import {
  getToday, getTodayCheckin, submitCheckin, listPlans, getPlan,
  type ExistingCheckin,
} from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import { fmtTime, fmtDate, relativeDay, todayIso } from "../../lib/format";
import type { PlanBlock, Insight, CheckinResponse, CheckinSummary } from "../../lib/types";

// ---------------------------------------------------------------------------
// Per-task reflection: 0–10 efficiency, then bucketed follow-up question
// with chips tailored to the task kind.
// ---------------------------------------------------------------------------

type Bucket = "skipped" | "underperformed" | "limited" | "optimal";

function bucketFor(score: number): Bucket {
  if (score === 0) return "skipped";
  if (score <= 4) return "underperformed";
  if (score <= 7) return "limited";
  return "optimal";
}

const BUCKET_QUESTION: Record<Bucket, string> = {
  skipped: "What stopped you from doing this?",
  underperformed: "What caused you to underperform?",
  limited: "What held you back from giving more?",
  optimal: "Anything you'd improve next time?",
};

const BUCKET_TONE: Record<Bucket, string> = {
  skipped: "border-brand-200 bg-brand-50",
  underperformed: "border-brand-200/70 bg-cream-100",
  limited: "border-taupe-200 bg-cream-50",
  optimal: "border-sage-200 bg-sage-50",
};

type ChipSet = Record<Bucket, Array<{ id: string; label: string }>>;

// ---------------------------------------------------------------------------
// Per-kind chip catalogues. Generic fallback covers any kind not enumerated.
// ---------------------------------------------------------------------------

const GENERIC_CHIPS: ChipSet = {
  skipped: [
    { id: "no_time", label: "No time" },
    { id: "low_energy", label: "Low energy" },
    { id: "schedule_clash", label: "Schedule clash" },
    { id: "not_motivated", label: "Not motivated" },
    { id: "forgot", label: "Forgot" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "low_energy", label: "Low energy" },
    { id: "stress", label: "Stress" },
    { id: "distractions", label: "Distractions" },
    { id: "started_late", label: "Started late" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "saved_for_later", label: "Saved energy for later" },
    { id: "didnt_push", label: "Didn't push hard enough" },
    { id: "got_distracted", label: "Got distracted" },
    { id: "time_crunch", label: "Time crunch" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "It was already optimal" },
    { id: "earlier_start", label: "Earlier start" },
    { id: "more_time", label: "Need more time" },
    { id: "other", label: "Other" },
  ],
};

const SLEEP_CHIPS: ChipSet = {
  skipped: [
    { id: "no_sleep", label: "Couldn't fall asleep" },
    { id: "stayed_up_working", label: "Stayed up working" },
    { id: "social_event", label: "Social event ran late" },
    { id: "anxious_thoughts", label: "Anxious / racing thoughts" },
    { id: "screens", label: "Screens too late" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "noisy", label: "Noise / disturbance" },
    { id: "stress", label: "Stress" },
    { id: "late_caffeine", label: "Caffeine too late" },
    { id: "late_meal", label: "Heavy / late meal" },
    { id: "screens", label: "Screens before bed" },
    { id: "alcohol", label: "Alcohol" },
    { id: "anxious_thoughts", label: "Racing thoughts" },
    { id: "woke_up_often", label: "Woke up often" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "went_to_bed_late", label: "Went to bed late" },
    { id: "woke_up_early", label: "Woke up earlier than planned" },
    { id: "light_sleep", label: "Felt like light sleep" },
    { id: "screens", label: "Late screens" },
    { id: "stress", label: "Mild stress" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Slept great" },
    { id: "earlier_bedtime", label: "Could go to bed even earlier" },
    { id: "wind_down_more", label: "Add more wind-down" },
    { id: "darker_room", label: "Darker / cooler room" },
    { id: "other", label: "Other" },
  ],
};

const EXERCISE_CHIPS: ChipSet = {
  skipped: [
    { id: "low_energy", label: "Low energy" },
    { id: "soreness", label: "Soreness / pain" },
    { id: "weather", label: "Weather" },
    { id: "no_time", label: "No time" },
    { id: "lacked_motivation", label: "Lacked motivation" },
    { id: "gym_busy", label: "Gym busy / closed" },
    { id: "injury", label: "Injury" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "poor_sleep", label: "Poor sleep" },
    { id: "underfueled", label: "Underfueled" },
    { id: "sore", label: "Pre-existing soreness" },
    { id: "low_energy", label: "Low energy" },
    { id: "rushed", label: "Rushed for time" },
    { id: "wrong_intensity", label: "Pushed too hard / not hard enough" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "saved_for_later", label: "Held back to recover" },
    { id: "form_focus", label: "Focused on form not load" },
    { id: "gym_busy", label: "Equipment unavailable" },
    { id: "time_crunch", label: "Cut session short" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Solid session" },
    { id: "increase_load", label: "Ready to increase load" },
    { id: "longer_session", label: "Could go longer" },
    { id: "morning_better", label: "Morning would be better" },
    { id: "other", label: "Other" },
  ],
};

const DEEP_WORK_CHIPS: ChipSet = {
  skipped: [
    { id: "meeting_overrun", label: "Meeting overran" },
    { id: "urgent_request", label: "Urgent request" },
    { id: "low_focus", label: "Couldn't focus" },
    { id: "no_setup", label: "Couldn't set up" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "distractions", label: "Distractions" },
    { id: "context_switching", label: "Context switching" },
    { id: "meeting_fatigue", label: "Meeting fatigue" },
    { id: "unclear_scope", label: "Unclear scope" },
    { id: "low_focus", label: "Mental fog" },
    { id: "tooling", label: "Tooling friction" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "interrupted", label: "Got interrupted" },
    { id: "shallow_thinking", label: "Stayed surface-level" },
    { id: "saved_energy", label: "Saved energy for later" },
    { id: "shorter_block", label: "Block was too short" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Great focus session" },
    { id: "longer_block", label: "Could've gone longer" },
    { id: "earlier_morning", label: "Move earlier in day" },
    { id: "more_blocks", label: "More of these per day" },
    { id: "other", label: "Other" },
  ],
};

const SHALLOW_CHIPS: ChipSet = {
  skipped: [
    { id: "no_time", label: "No time" },
    { id: "deep_work_overran", label: "Deep work spilled over" },
    { id: "low_priority", label: "Felt low priority" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "rushed", label: "Rushed" },
    { id: "fatigue", label: "Fatigue" },
    { id: "distractions", label: "Distractions" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "incomplete", label: "Got partial done" },
    { id: "interruptions", label: "Interruptions" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Knocked it out" },
    { id: "batch_more", label: "Batch more of these" },
    { id: "other", label: "Other" },
  ],
};

const MEAL_CHIPS: ChipSet = {
  skipped: [
    { id: "no_time", label: "No time" },
    { id: "no_appetite", label: "No appetite" },
    { id: "no_food_available", label: "Nothing available" },
    { id: "intermittent_fast", label: "Intentional fast" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "rushed", label: "Ate too fast" },
    { id: "wrong_macros", label: "Off-target macros" },
    { id: "overate", label: "Overate" },
    { id: "undereat", label: "Undereaten" },
    { id: "ultra_processed", label: "Ultra-processed" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "convenience", label: "Picked convenience over quality" },
    { id: "small_portion", label: "Portion was light" },
    { id: "missed_protein", label: "Missed protein target" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Hit the goal" },
    { id: "improve_protein", label: "Could add more protein" },
    { id: "more_veg", label: "Could add more veg" },
    { id: "earlier_meal", label: "Earlier next time" },
    { id: "other", label: "Other" },
  ],
};

const MEAL_PREP_CHIPS: ChipSet = {
  skipped: [
    { id: "no_time", label: "No time" },
    { id: "no_groceries", label: "Out of groceries" },
    { id: "tired", label: "Too tired" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "rushed", label: "Rushed" },
    { id: "skipped_steps", label: "Skipped some steps" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "smaller_batch", label: "Did a smaller batch" },
    { id: "missed_protein", label: "Skipped protein prep" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Set up for the week" },
    { id: "bigger_batch", label: "Could batch bigger" },
    { id: "other", label: "Other" },
  ],
};

const MINDFULNESS_CHIPS: ChipSet = {
  skipped: [
    { id: "no_time", label: "No time" },
    { id: "felt_pointless", label: "Felt pointless today" },
    { id: "couldnt_settle", label: "Couldn't settle" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "racing_thoughts", label: "Racing thoughts" },
    { id: "noise", label: "Noisy environment" },
    { id: "tired", label: "Drowsy / fell asleep" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "short", label: "Cut it short" },
    { id: "distracted", label: "Distracted" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Felt grounded" },
    { id: "longer", label: "Could go longer" },
    { id: "different_time", label: "Try a different time" },
    { id: "other", label: "Other" },
  ],
};

const WIND_DOWN_CHIPS: ChipSet = {
  skipped: [
    { id: "still_working", label: "Still working" },
    { id: "screens", label: "On screens" },
    { id: "social", label: "Out / social" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "screens", label: "Too much screen time" },
    { id: "stress", label: "Stress" },
    { id: "late_food", label: "Ate late" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "short", label: "Too short" },
    { id: "distracted", label: "Distracted" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Eased into bed" },
    { id: "longer", label: "Start earlier next time" },
    { id: "other", label: "Other" },
  ],
};

const MEETING_CHIPS: ChipSet = {
  skipped: [
    { id: "rescheduled", label: "Rescheduled" },
    { id: "missed", label: "Missed it" },
    { id: "no_longer_needed", label: "No longer needed" },
    { id: "other", label: "Other" },
  ],
  underperformed: [
    { id: "unprepared", label: "Unprepared" },
    { id: "distracted", label: "Distracted" },
    { id: "wrong_attendees", label: "Wrong attendees" },
    { id: "ran_long", label: "Ran long" },
    { id: "other", label: "Other" },
  ],
  limited: [
    { id: "stayed_quiet", label: "Stayed quiet" },
    { id: "ran_short", label: "Cut short" },
    { id: "other", label: "Other" },
  ],
  optimal: [
    { id: "no_change", label: "Productive meeting" },
    { id: "shorter", label: "Could be shorter" },
    { id: "async", label: "Could be async" },
    { id: "other", label: "Other" },
  ],
};

const KIND_CHIPS: Record<string, ChipSet> = {
  sleep: SLEEP_CHIPS,
  exercise: EXERCISE_CHIPS,
  deep_work: DEEP_WORK_CHIPS,
  shallow: SHALLOW_CHIPS,
  meal: MEAL_CHIPS,
  meal_prep: MEAL_PREP_CHIPS,
  mindfulness: MINDFULNESS_CHIPS,
  mental_offload: MINDFULNESS_CHIPS,
  reflection: MINDFULNESS_CHIPS,
  wind_down: WIND_DOWN_CHIPS,
  meeting: MEETING_CHIPS,
  admin: SHALLOW_CHIPS,
  review: SHALLOW_CHIPS,
  networking: MEETING_CHIPS,
};

function chipsFor(kind: string, bucket: Bucket): Array<{ id: string; label: string }> {
  return (KIND_CHIPS[kind] ?? GENERIC_CHIPS)[bucket];
}

// ---------------------------------------------------------------------------

interface TaskState {
  block_id: string;
  score: number | null;
  reasons: string[];
  freetext: string;
}

// 1-5 emoji scale for motivation + mood (bad → great).
const FACE_SCALE: Array<{ value: number; emoji: string; label: string }> = [
  { value: 1, emoji: "😞", label: "Bad" },
  { value: 2, emoji: "🙁", label: "Off" },
  { value: 3, emoji: "😐", label: "Okay" },
  { value: 4, emoji: "🙂", label: "Good" },
  { value: 5, emoji: "😄", label: "Great" },
];

const LOW_MOTIVATION_CHIPS = [
  { id: "poor_sleep", label: "Poor sleep" },
  { id: "stress", label: "Stress / overwhelm" },
  { id: "no_clear_goal", label: "Unclear priorities" },
  { id: "monotony", label: "Monotony" },
  { id: "burnout", label: "Burnout" },
  { id: "no_energy", label: "Low energy" },
  { id: "external_pressure", label: "External pressure" },
  { id: "other", label: "Other" },
];

const HIGH_MOTIVATION_CHIPS = [
  { id: "good_sleep", label: "Good sleep" },
  { id: "clear_goal", label: "Clear goal" },
  { id: "momentum", label: "Momentum / streak" },
  { id: "workout", label: "Workout boost" },
  { id: "social", label: "Good social" },
  { id: "novelty", label: "Novelty / variety" },
  { id: "focused_time", label: "Got focused time" },
  { id: "other", label: "Other" },
];

const LOW_MOOD_CHIPS = [
  { id: "poor_sleep", label: "Poor sleep" },
  { id: "conflict", label: "Conflict / argument" },
  { id: "loneliness", label: "Loneliness" },
  { id: "weather", label: "Weather" },
  { id: "stress", label: "Stress" },
  { id: "hunger_diet", label: "Off food / hunger" },
  { id: "soreness", label: "Soreness / illness" },
  { id: "doomscroll", label: "Doomscrolling" },
  { id: "other", label: "Other" },
];

const HIGH_MOOD_CHIPS = [
  { id: "good_sleep", label: "Good sleep" },
  { id: "outdoors", label: "Time outdoors" },
  { id: "social", label: "Good social time" },
  { id: "workout", label: "Workout" },
  { id: "achievement", label: "Got things done" },
  { id: "healthy_meal", label: "Healthy meal" },
  { id: "rest", label: "Real rest" },
  { id: "other", label: "Other" },
];

type Page = "scores" | "reasons";
type Mode = "loading" | "fresh" | "already_done" | "editing";

// ---------------------------------------------------------------------------
// "Quick signals" — self-reported yesterday-behaviour used by scoring rules
// that can't be observed from the plan itself (see api/scoring/severity.py
// + api/services/severity_state.py). Optional; folded into the same
// `answers` blob as everything else. Gated by block kind so we don't ask
// about deep-work distractions on a day with no deep-work block, etc.
// ---------------------------------------------------------------------------

type QuickFlag = "yes" | "no" | null;

const QUICK_SLEEP_QUESTIONS: Array<{ q: string; label: string }> = [
  { q: "caffeine_after_14", label: "Caffeine after 2pm?" },
  { q: "screen_before_sleep", label: "Screens within 45 min of bed?" },
];
const QUICK_DEEPWORK_QUESTIONS: Array<{ q: string; label: string }> = [
  { q: "phone_during_deepwork", label: "Phone present during deep work?" },
  { q: "recall_logged", label: "Did active-recall practice?" },
  { q: "spaced_review_done", label: "Reviewed material from 48h+ ago?" },
];
const QUICK_GENERAL_QUESTIONS: Array<{ q: string; label: string }> = [
  { q: "social_contact_24h", label: "Real social contact today?" },
  { q: "sunlight_within_60min", label: "Sunlight within 60 min of waking?" },
  { q: "meal_times_consistent", label: "Meals around your usual times?" },
];
const ALL_QUICK_QS = new Set(
  [...QUICK_SLEEP_QUESTIONS, ...QUICK_DEEPWORK_QUESTIONS, ...QUICK_GENERAL_QUESTIONS].map((x) => x.q),
);

export default function ReflectPage() {
  const router = useRouter();
  const [plan, setPlan] = useState<Awaited<ReturnType<typeof getToday>> | null>(null);
  const [existing, setExisting] = useState<ExistingCheckin | null>(null);
  const [mode, setMode] = useState<Mode>("loading");
  const [tasks, setTasks] = useState<Record<string, TaskState>>({});
  const [motivation, setMotivation] = useState<number | null>(null);
  const [mood, setMood] = useState<number | null>(null);
  const [motivationReasons, setMotivationReasons] = useState<string[]>([]);
  const [motivationNote, setMotivationNote] = useState("");
  const [moodReasons, setMoodReasons] = useState<string[]>([]);
  const [moodNote, setMoodNote] = useState("");
  const [quickFlags, setQuickFlags] = useState<Record<string, QuickFlag>>({});
  const [bedtimeActual, setBedtimeActual] = useState("");
  const [page, setPage] = useState<Page>("scores");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CheckinResponse | null>(null);

  const blocks = useMemo<PlanBlock[]>(() => {
    const arr = plan?.blocks ?? [];
    // Sleep first — we ask about last night's sleep before today's tasks.
    return [...arr].sort((a, b) => {
      const sa = a.kind === "sleep" ? 0 : 1;
      const sb = b.kind === "sleep" ? 0 : 1;
      if (sa !== sb) return sa - sb;
      return 0;
    });
  }, [plan]);

  function keyOf(b: PlanBlock, i: number): string {
    return b.block_id || `idx-${i}`;
  }

  const hasSleepBlock = useMemo(() => blocks.some((b) => b.kind === "sleep"), [blocks]);
  const hasDeepWorkBlock = useMemo(
    () => blocks.some((b) => b.kind === "deep_work" || b.kind === "shallow"),
    [blocks],
  );

  const [priorPlan, setPriorPlan] = useState<{ plan_id: string; date: string } | null>(null);

  // Initial load: today's plan + any existing checkin. We DO NOT silently fall
  // back to yesterday's plan — if today is empty, surface that explicitly and
  // let the user opt in to reflecting on yesterday. Otherwise the reflect view
  // and /today view show different tasks, which is confusing.
  useEffect(() => {
    let alive = true;
    (async () => {
      const [pRes, eRes] = await Promise.allSettled([getToday(), getTodayCheckin()]);
      if (!alive) return;
      if (pRes.status === "fulfilled") {
        const today = pRes.value;
        setPlan(today);
        if ((today?.blocks?.length ?? 0) === 0) {
          // Probe for the most recent prior plan with blocks so we can offer
          // a clearly-labelled fallback.
          try {
            const todayIsoStr = today?.date ?? todayIso();
            const sinceDate = new Date(todayIsoStr + "T00:00:00");
            sinceDate.setDate(sinceDate.getDate() - 7);
            const since = sinceDate.toISOString().slice(0, 10);
            const list = await listPlans({ since, until: todayIsoStr });
            if (!alive) return;
            const recent = (list.items ?? [])
              .filter((p) => p.plan_date < todayIsoStr)
              .sort((a, b) => b.plan_date.localeCompare(a.plan_date))[0];
            if (recent) {
              setPriorPlan({ plan_id: recent.plan_id, date: recent.plan_date });
            }
          } catch {
            // Best-effort probe — ignore failures.
          }
        }
      } else {
        const err = pRes.reason;
        setError(err instanceof AroApiError ? err.body.title : String(err));
      }
      const existingVal = eRes.status === "fulfilled" ? eRes.value : null;
      setExisting(existingVal);
      setMode(existingVal ? "already_done" : "fresh");
    })();
    return () => { alive = false; };
  }, []);

  async function reflectOnPrior() {
    if (!priorPlan) return;
    try {
      const full = await getPlan(priorPlan.plan_id);
      setPlan((prev) => ({
        ...(prev ?? {} as Awaited<ReturnType<typeof getToday>>),
        plan_id: full.plan_id,
        date: full.plan_date,
        blocks: (full.blocks as PlanBlock[]) ?? [],
        decisions: (full.decisions as Awaited<ReturnType<typeof getToday>>["decisions"]) ?? [],
      }));
      setPriorPlan(null);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    }
  }

  function setScore(block_id: string, score: number) {
    setTasks((prev) => {
      const cur = prev[block_id] ?? {
        block_id, score: null, reasons: [], freetext: "",
      };
      // If the score changes bucket, the previously-selected reasons no
      // longer apply — clear them. If the score is unchanged, keep state.
      const oldBucket = cur.score === null ? null : bucketFor(cur.score);
      const newBucket = bucketFor(score);
      const bucketChanged = oldBucket !== null && oldBucket !== newBucket;
      return {
        ...prev,
        [block_id]: {
          ...cur,
          score,
          reasons: bucketChanged ? [] : cur.reasons,
          freetext: bucketChanged ? "" : cur.freetext,
        },
      };
    });
  }

  function toggleReason(block_id: string, id: string) {
    setTasks((prev) => {
      const cur = prev[block_id]!;
      const has = cur.reasons.includes(id);
      const reasons = has ? cur.reasons.filter((x) => x !== id) : [...cur.reasons, id];
      return { ...prev, [block_id]: { ...cur, reasons } };
    });
  }

  function setFreetext(block_id: string, freetext: string) {
    setTasks((prev) => ({ ...prev, [block_id]: { ...prev[block_id]!, freetext } }));
  }

  // Build the editable task map from an existing checkin's answers.
  function startEditing() {
    if (!existing || !plan) {
      setMode("editing");
      return;
    }
    const initial: Record<string, TaskState> = {};
    for (let i = 0; i < blocks.length; i++) {
      const b = blocks[i];
      const k = keyOf(b, i);
      initial[k] = { block_id: k, score: null, reasons: [], freetext: "" };
    }
    const flags: Record<string, QuickFlag> = {};
    let bedtime = "";
    for (const a of existing.answers) {
      if (a.q === "motivation") {
        const n = Number(a.a);
        if (!Number.isNaN(n)) setMotivation(n);
        continue;
      }
      if (a.q === "motivation_reason") {
        setMotivationReasons((a.a || "").split(",").filter(Boolean));
        continue;
      }
      if (a.q === "motivation_note") { setMotivationNote(a.a || ""); continue; }
      if (a.q === "mood_reason") {
        setMoodReasons((a.a || "").split(",").filter(Boolean));
        continue;
      }
      if (a.q === "mood_note") { setMoodNote(a.a || ""); continue; }
      if (a.q === "bedtime_actual") { bedtime = a.a || ""; continue; }
      if (ALL_QUICK_QS.has(a.q)) { flags[a.q] = a.a === "true" ? "yes" : "no"; continue; }
      const k = a.block_id;
      if (!k || !initial[k]) continue;
      if (a.q === "task_score") {
        const n = Number(a.a);
        if (!Number.isNaN(n)) initial[k].score = n;
      } else if (a.q.startsWith("task_reason_")) {
        initial[k].reasons = (a.a || "").split(",").filter(Boolean);
      } else if (a.q === "task_note") {
        initial[k].freetext = a.a || "";
      }
    }
    if (existing.mood != null) setMood(existing.mood);
    setTasks(initial);
    setQuickFlags(flags);
    setBedtimeActual(bedtime);
    setPage("scores");
    setMode("editing");
  }

  const allRated = blocks.length > 0
    && motivation !== null
    && mood !== null
    && blocks.every((b, i) => {
      const t = tasks[keyOf(b, i)];
      return t?.score !== null && t?.score !== undefined;
    });

  async function submit() {
    setSubmitting(true);
    setError(null);
    const answers: Array<{ q: string; block_id?: string; a: string }> = [];
    if (motivation !== null) {
      answers.push({ q: "motivation", a: String(motivation) });
      if (motivationReasons.length > 0) {
        answers.push({ q: "motivation_reason", a: motivationReasons.join(",") });
      }
      if (motivationNote.trim()) {
        answers.push({ q: "motivation_note", a: motivationNote.trim() });
      }
    }
    if (mood !== null) {
      if (moodReasons.length > 0) {
        answers.push({ q: "mood_reason", a: moodReasons.join(",") });
      }
      if (moodNote.trim()) {
        answers.push({ q: "mood_note", a: moodNote.trim() });
      }
    }
    blocks.forEach((b, i) => {
      const k = keyOf(b, i);
      const t = tasks[k];
      if (!t || t.score === null) return;
      answers.push({ q: "task_score", block_id: k, a: String(t.score) });
      const bk = bucketFor(t.score);
      if (t.reasons.length > 0) {
        answers.push({ q: `task_reason_${bk}`, block_id: k, a: t.reasons.join(",") });
      }
      if (t.freetext.trim()) {
        answers.push({ q: "task_note", block_id: k, a: t.freetext.trim() });
      }
    });
    for (const { q } of QUICK_SLEEP_QUESTIONS) {
      if (hasSleepBlock && quickFlags[q]) {
        answers.push({ q, a: quickFlags[q] === "yes" ? "true" : "false" });
      }
    }
    if (hasSleepBlock && bedtimeActual) {
      answers.push({ q: "bedtime_actual", a: bedtimeActual });
    }
    for (const { q } of QUICK_DEEPWORK_QUESTIONS) {
      if (hasDeepWorkBlock && quickFlags[q]) {
        answers.push({ q, a: quickFlags[q] === "yes" ? "true" : "false" });
      }
    }
    for (const { q } of QUICK_GENERAL_QUESTIONS) {
      if (quickFlags[q]) {
        answers.push({ q, a: quickFlags[q] === "yes" ? "true" : "false" });
      }
    }
    try {
      const r = await submitCheckin({
        date: plan?.date ?? todayIso(),
        energy: medianBucket14(blocks.map((b, i) => tasks[keyOf(b, i)]?.score ?? 5)),
        mood: mood ?? 3,
        answers,
        freetext: null,
      });
      setResult(r);
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
    } finally {
      setSubmitting(false);
    }
  }

  // ----- Render branches -------------------------------------------------

  if (result) {
    return (
      <SummaryView
        insight={result.insight}
        summary={result.summary}
        onDone={() => router.push("/today?generating=tomorrow")}
      />
    );
  }

  if (mode === "loading") {
    return <p className="text-sm text-cocoa-500">Loading…</p>;
  }

  if (mode === "already_done" && existing) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">Reflection submitted</h1>
        <Card>
          <p className="text-sm text-cocoa-700">
            You&apos;ve already reflected on today. You can update your feedback or
            head back to today&apos;s plan.
          </p>
          {existing.answers.filter((a) => a.q === "task_score").length > 0 && (
            <p className="mt-2 text-xs text-cocoa-500">
              {existing.answers.filter((a) => a.q === "task_score").length} task
              {existing.answers.filter((a) => a.q === "task_score").length === 1 ? "" : "s"} rated.
            </p>
          )}
        </Card>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={startEditing}>Modify feedback</Button>
          <Button onClick={() => router.push("/today?generating=tomorrow")}>
            Plan tomorrow
          </Button>
        </div>
      </div>
    );
  }

  if (blocks.length === 0) {
    return (
      <Card>
        <CardTitle>Nothing to reflect on today</CardTitle>
        <p className="mt-2 text-sm text-cocoa-700">
          Today&apos;s plan doesn&apos;t have any blocks. {priorPlan ? "You can reflect on your most recent plan instead." : ""}
        </p>
        {priorPlan && (
          <div className="mt-3 rounded-2xl border border-cream-300 bg-cream-100 p-3">
            <p className="text-xs text-cocoa-700">
              Most recent plan: <span className="font-medium text-cocoa-900">{fmtDate(priorPlan.date)}</span>
              {" "}({relativeDay(priorPlan.date) ?? "earlier"})
            </p>
          </div>
        )}
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <Link href="/today" className="self-center text-sm text-cocoa-700 hover:underline">Back to today</Link>
          {priorPlan && (
            <Button variant="outline" onClick={reflectOnPrior}>
              Reflect on {relativeDay(priorPlan.date) ?? fmtDate(priorPlan.date)}
            </Button>
          )}
          <Button onClick={() => router.push("/today?generating=tomorrow")}>
            Plan tomorrow
          </Button>
        </div>
      </Card>
    );
  }

  const planDate = plan?.date ?? todayIso();
  const reflectLabel = relativeDay(planDate);
  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">
          {page === "scores" ? "Step 1 of 2 · Rate" : "Step 2 of 2 · Why"}
        </p>
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">
          End of day{reflectLabel ? ` — ${reflectLabel}` : ""}
        </h1>
        <p className="text-xs text-cocoa-500">{fmtDate(planDate)}</p>
      </div>
      <p className="text-sm text-cocoa-700">
        {page === "scores"
          ? "Rate how each task went today. We start with last night's sleep."
          : "A quick why for each — pick what fits and add anything else."}
      </p>

      {error && <ErrorBanner title="Could not submit reflection" detail={error} />}

      {page === "scores" && (
        <div className="space-y-3">
          <FaceCard
            title="How motivated were you throughout the day?"
            value={motivation}
            onChange={setMotivation}
          />
          <FaceCard
            title="How was your mood?"
            value={mood}
            onChange={setMood}
          />
          {blocks.map((b, i) => {
            const k = keyOf(b, i);
            const isSleep = b.kind === "sleep";
            return (
              <Card key={k}>
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-sm text-cocoa-900">
                    <span className="font-medium capitalize">
                      {isSleep ? "Last night's sleep" : b.kind.replace(/_/g, " ")}
                    </span>{" "}
                    <span className="tabular text-xs text-cocoa-500">
                      at {fmtTime(b.start)}
                    </span>
                  </p>
                  <ScoreBadge score={tasks[k]?.score ?? null} />
                </div>
                <div className="mt-3">
                  <p className="mb-1.5 text-[10px] uppercase tracking-wider text-cocoa-500">
                    0 = skipped · 10 = best possible
                  </p>
                  <Score
                    value={tasks[k]?.score ?? null}
                    onChange={(v) => setScore(k, v)}
                  />
                </div>
              </Card>
            );
          })}
          <div className="flex items-center justify-between gap-2 pt-1">
            {mode === "editing" ? (
              <Button variant="ghost" onClick={() => setMode("already_done")}>
                Cancel
              </Button>
            ) : (
              <Link href="/today" className="text-xs text-cocoa-500 hover:text-cocoa-900 hover:underline">
                Back to today
              </Link>
            )}
            <Button onClick={() => setPage("reasons")} disabled={!allRated}>
              Continue
            </Button>
          </div>
        </div>
      )}

      {page === "reasons" && (
        <div className="space-y-3">
          {motivation !== null && motivation <= 3 && (
            <FollowupCard
              title="What caused low motivation?"
              chips={LOW_MOTIVATION_CHIPS}
              selected={motivationReasons}
              onToggle={(id) => toggleInList(setMotivationReasons, id)}
              note={motivationNote}
              onNote={setMotivationNote}
              tone="border-brand-200/70 bg-brand-50"
            />
          )}
          {motivation !== null && motivation >= 4 && (
            <FollowupCard
              title="Great — what fuelled the motivation?"
              chips={HIGH_MOTIVATION_CHIPS}
              selected={motivationReasons}
              onToggle={(id) => toggleInList(setMotivationReasons, id)}
              note={motivationNote}
              onNote={setMotivationNote}
              tone="border-sage-200 bg-sage-50"
            />
          )}
          {mood !== null && mood <= 3 && (
            <FollowupCard
              title="What caused the low mood?"
              chips={LOW_MOOD_CHIPS}
              selected={moodReasons}
              onToggle={(id) => toggleInList(setMoodReasons, id)}
              note={moodNote}
              onNote={setMoodNote}
              tone="border-brand-200/70 bg-brand-50"
            />
          )}
          {mood !== null && mood >= 4 && (
            <FollowupCard
              title="Great — what made the mood good?"
              chips={HIGH_MOOD_CHIPS}
              selected={moodReasons}
              onToggle={(id) => toggleInList(setMoodReasons, id)}
              note={moodNote}
              onNote={setMoodNote}
              tone="border-sage-200 bg-sage-50"
            />
          )}
          <QuickSignalsCard
            hasSleepBlock={hasSleepBlock}
            hasDeepWorkBlock={hasDeepWorkBlock}
            flags={quickFlags}
            onFlag={(q, v) => setQuickFlags((prev) => ({ ...prev, [q]: v }))}
            bedtimeActual={bedtimeActual}
            onBedtimeActual={setBedtimeActual}
          />
          {blocks.map((b, i) => {
            const k = keyOf(b, i);
            const t = tasks[k];
            if (!t || t.score === null) return null;
            const bk = bucketFor(t.score);
            // R1: don't pester the user on mid-range scores (5-7) — the
            // self-rating already says "fine, no notes". Surface follow-up
            // only when there's a real signal to capture.
            if (t.score >= 5 && t.score <= 7) return null;
            const chips = chipsFor(b.kind, bk);
            const isSleep = b.kind === "sleep";
            const positive = t.score >= 8;
            const question = positive ? "What worked well here?" : BUCKET_QUESTION[bk];
            return (
              <div key={k} className={`rounded-2xl border p-4 ${BUCKET_TONE[bk]}`}>
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-sm text-cocoa-900">
                    <span className="font-medium capitalize">
                      {isSleep ? "Last night's sleep" : b.kind.replace(/_/g, " ")}
                    </span>{" "}
                    <span className="tabular text-xs text-cocoa-500">
                      at {fmtTime(b.start)}
                    </span>
                  </p>
                  <ScoreBadge score={t.score} />
                </div>
                <p className="mt-2 text-sm font-medium text-cocoa-900">
                  {question}
                </p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {chips.map((c) => (
                    <Chip
                      key={c.id}
                      selected={t.reasons.includes(c.id)}
                      onClick={() => toggleReason(k, c.id)}
                    >
                      {c.label}
                    </Chip>
                  ))}
                </div>
                <div className="mt-3">
                  <Textarea
                    rows={2}
                    value={t.freetext}
                    onChange={(e) => setFreetext(k, e.target.value)}
                    placeholder="Anything else? (optional)"
                  />
                </div>
              </div>
            );
          })}

          <div className="flex items-center justify-between gap-2 pt-1">
            <Button variant="outline" onClick={() => setPage("scores")} disabled={submitting}>
              Back
            </Button>
            <Button onClick={submit} disabled={submitting}>
              {submitting ? "Submitting…" : (mode === "editing" ? "Save changes" : "Submit reflection")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function toggleInList(
  setter: React.Dispatch<React.SetStateAction<string[]>>,
  id: string,
) {
  setter((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]);
}

function FaceCard({
  title, value, onChange,
}: { title: string; value: number | null; onChange: (n: number) => void }) {
  return (
    <Card>
      <p className="text-sm font-medium text-cocoa-900">{title}</p>
      <div className="mt-3 grid grid-cols-5 gap-1.5">
        {FACE_SCALE.map((f) => {
          const active = value === f.value;
          return (
            <button
              key={f.value}
              type="button"
              onClick={() => onChange(f.value)}
              aria-label={f.label}
              className={`flex flex-col items-center gap-1 rounded-2xl border px-1 py-2.5 transition-colors ${
                active
                  ? "border-brand-700 bg-brand-100 text-brand-900 shadow-sm shadow-brand-900/15"
                  : "border-taupe-300 bg-cream-50 text-cocoa-700 hover:bg-cream-100"
              }`}
            >
              <span className="text-2xl leading-none">{f.emoji}</span>
              <span className={`text-[10px] ${active ? "text-brand-800 font-medium" : "text-cocoa-500"}`}>
                {f.label}
              </span>
            </button>
          );
        })}
      </div>
    </Card>
  );
}

function FollowupCard({
  title, chips, selected, onToggle, note, onNote, tone,
}: {
  title: string;
  chips: Array<{ id: string; label: string }>;
  selected: string[];
  onToggle: (id: string) => void;
  note: string;
  onNote: (v: string) => void;
  tone: string;
}) {
  return (
    <div className={`rounded-2xl border p-4 ${tone}`}>
      <p className="text-sm font-medium text-cocoa-900">{title}</p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {chips.map((c) => (
          <Chip
            key={c.id}
            selected={selected.includes(c.id)}
            onClick={() => onToggle(c.id)}
          >
            {c.label}
          </Chip>
        ))}
      </div>
      <div className="mt-3">
        <Textarea
          rows={2}
          value={note}
          onChange={(e) => onNote(e.target.value)}
          placeholder="Anything else? (optional)"
        />
      </div>
    </div>
  );
}

function QuickToggleRow({
  label, value, onChange,
}: { label: string; value: QuickFlag; onChange: (v: QuickFlag) => void }) {
  return (
    <div className="flex items-center justify-between gap-2 py-2">
      <p className="text-sm text-cocoa-700">{label}</p>
      <div className="flex gap-1.5">
        <Chip selected={value === "yes"} onClick={() => onChange(value === "yes" ? null : "yes")}>
          Yes
        </Chip>
        <Chip selected={value === "no"} onClick={() => onChange(value === "no" ? null : "no")}>
          No
        </Chip>
      </div>
    </div>
  );
}

function QuickSignalsCard({
  hasSleepBlock, hasDeepWorkBlock, flags, onFlag, bedtimeActual, onBedtimeActual,
}: {
  hasSleepBlock: boolean;
  hasDeepWorkBlock: boolean;
  flags: Record<string, QuickFlag>;
  onFlag: (q: string, v: QuickFlag) => void;
  bedtimeActual: string;
  onBedtimeActual: (v: string) => void;
}) {
  if (!hasSleepBlock && !hasDeepWorkBlock && QUICK_GENERAL_QUESTIONS.length === 0) return null;
  return (
    <Card>
      <p className="text-sm font-medium text-cocoa-900">A few quick signals</p>
      <p className="mt-0.5 text-xs text-cocoa-500">
        Optional — helps tune tomorrow&apos;s plan.
      </p>
      <div className="mt-1 divide-y divide-cream-200">
        {hasSleepBlock && (
          <>
            {QUICK_SLEEP_QUESTIONS.map(({ q, label }) => (
              <QuickToggleRow key={q} label={label} value={flags[q] ?? null} onChange={(v) => onFlag(q, v)} />
            ))}
            <div className="py-2">
              <Input
                type="time"
                label="Actual bedtime"
                value={bedtimeActual}
                onChange={(e) => onBedtimeActual(e.target.value)}
              />
            </div>
          </>
        )}
        {hasDeepWorkBlock && QUICK_DEEPWORK_QUESTIONS.map(({ q, label }) => (
          <QuickToggleRow key={q} label={label} value={flags[q] ?? null} onChange={(v) => onFlag(q, v)} />
        ))}
        {QUICK_GENERAL_QUESTIONS.map(({ q, label }) => (
          <QuickToggleRow key={q} label={label} value={flags[q] ?? null} onChange={(v) => onFlag(q, v)} />
        ))}
      </div>
    </Card>
  );
}

function medianBucket14(scores: number[]): number {
  const sorted = [...scores].sort((a, b) => a - b);
  const m = sorted.length === 0 ? 5 : sorted[Math.floor(sorted.length / 2)];
  if (m === 0) return 1;
  if (m <= 3) return 2;
  if (m <= 6) return 3;
  return 4;
}

function ScoreBadge({ score }: { score: number | null }) {
  if (score === null || score === undefined) {
    return <span className="text-[10px] uppercase tracking-wider text-cocoa-400">unrated</span>;
  }
  const tone =
    score === 0 ? "bg-brand-700 text-cream-50" :
    score <= 4 ? "bg-brand-100 text-brand-700" :
    score <= 7 ? "bg-cream-200 text-cocoa-700" :
                 "bg-sage-100 text-sage-700";
  return <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium tabular ${tone}`}>{score}/10</span>;
}

function penaltyTone(p: number): string {
  if (p >= 8) return "bg-brand-700 text-cream-50";
  if (p >= 5) return "bg-brand-100 text-brand-700";
  if (p >= 2) return "bg-cream-200 text-cocoa-700";
  return "bg-sage-100 text-sage-700";
}

function SummaryView({
  insight, summary, onDone,
}: { insight: Insight; summary: CheckinSummary | null; onDone: () => void }) {
  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">Day debrief</p>
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">How today went</h1>
        <p className="text-sm text-cocoa-500">
          How each task went, why, and what to try tomorrow.
        </p>
      </div>

      {summary && (
        <Card>
          <div className="flex items-baseline justify-between">
            <CardTitle>Total penalty</CardTitle>
            <span className={`tabular rounded-full px-2.5 py-0.5 text-sm font-medium ${penaltyTone(summary.total_penalty / Math.max(summary.per_block.length, 1))}`}>
              {summary.total_penalty.toFixed(1)} / {summary.max_penalty.toFixed(0)}
            </span>
          </div>
          {summary.overall.motivation && (
            <p className="mt-2 text-sm leading-relaxed text-cocoa-700">{summary.overall.motivation}</p>
          )}
          {(summary.overall.top_suggestions?.length ?? 0) > 0 && (
            <div className="mt-3">
              <p className="text-xs font-medium uppercase tracking-wider text-brand-700">
                Tomorrow&apos;s levers
              </p>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm text-cocoa-700">
                {summary.overall.top_suggestions!.map((t, i) => (
                  <li key={i}>{t}</li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      )}

      {summary && summary.per_block.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium uppercase tracking-wider text-cocoa-500">
            Per-task breakdown
          </p>
          {summary.per_block.map((b) => (
            <Card key={b.block_id}>
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium capitalize text-cocoa-900">{b.title}</p>
                  <p className="text-[11px] text-cocoa-500">
                    score {b.score}/10 · {b.reasons.length} reason{b.reasons.length === 1 ? "" : "s"}
                  </p>
                </div>
                <span className={`tabular rounded-full px-2 py-0.5 text-[11px] font-medium ${penaltyTone(b.penalty)}`}>
                  −{b.penalty.toFixed(1)}
                </span>
              </div>
              {b.reasons.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1">
                  {b.reasons.map((r) => (
                    <span key={r} className="rounded-full bg-cream-200 px-2 py-0.5 text-[10px] text-cocoa-700">
                      {r.replace(/_/g, " ")}
                    </span>
                  ))}
                </div>
              )}
              <p className="mt-2 text-sm text-cocoa-700">
                <span className="font-medium text-cocoa-900">Why:</span> {b.why}
              </p>
              <p className="mt-1 text-sm text-cocoa-700">
                <span className="font-medium text-cocoa-900">Next time:</span> {b.suggestion}
              </p>
              {b.note && (
                <p className="mt-2 rounded-xl bg-cream-100 px-2.5 py-1.5 text-xs italic text-cocoa-700">
                  Your note: &ldquo;{b.note}&rdquo;
                </p>
              )}
            </Card>
          ))}
        </div>
      )}

      <Card>
        <div className="flex items-center gap-2">
          <Pill tone="info">insight</Pill>
          {insight.domain && (
            <span className="text-xs text-cocoa-500 capitalize">{insight.domain}</span>
          )}
        </div>
        <p className="mt-2 text-sm leading-relaxed text-cocoa-900">{insight.text}</p>
        {insight.suggestion && (
          <p className="mt-2 text-sm text-cocoa-700">
            <span className="font-medium text-cocoa-900">→ </span>
            {insight.suggestion}
          </p>
        )}
      </Card>

      <p className="text-xs text-cocoa-500">
        We&apos;ll factor this into tomorrow&apos;s plan.
      </p>
      <div className="flex justify-end">
        <Button onClick={onDone}>Done</Button>
      </div>
    </div>
  );
}
