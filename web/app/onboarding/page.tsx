"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "../../components/ui/Button";
import { Card, CardTitle } from "../../components/ui/Card";
import { Pill } from "../../components/ui/Pill";
import { Toggle, Chip } from "../../components/ui/Toggle";
import { Textarea } from "../../components/ui/Input";
import { ReasonLine } from "../../components/ui/ReasonLine";
import { ErrorBanner } from "../../components/ui/Empty";
import { BlockDetailsSheet } from "../../components/today/BlockDetailsSheet";
import { submitOnboarding, acceptPlan, type OnboardingPayload } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import { fmtTimeRangeShort } from "../../lib/format";
import type {
  Domain, Difficulty, OnboardingResponse, PlanBlock,
} from "../../lib/types";

// ---------------------------------------------------------------------------
// State + step machine
// ---------------------------------------------------------------------------

const ALL_DOMAINS: Array<{ id: Domain; label: string }> = [
  { id: "fitness", label: "Fitness" },
  { id: "diet", label: "Diet" },
  { id: "learning", label: "Learning" },
  { id: "sleep", label: "Sleep" },
  { id: "career", label: "Career" },
  { id: "mental", label: "Mental & Recovery" },
];

const DIFFICULTY_COPY: Record<Difficulty, string> = {
  easy: "We'll forgive misses. Penalties softened ×0.7.",
  medium: "Default. You picked the goal; we'll hold you to it.",
  hard: "Strict. Penalties amplified ×1.5. Pick this if you want the system to push back.",
};

type Step = 1 | 1.5 | 2 | 3 | 4;

interface ScheduleBlock {
  from: string; // "HH:MM"
  to: string;   // "HH:MM"
  label: string;
}

type TimeBucket = "morning" | "midday" | "evening" | "";

interface FormState {
  domains: Domain[];
  difficulty: Partial<Record<Domain, Difficulty>>;
  goalsFreetext: Partial<Record<Domain, string>>;
  wakeTime: string;
  workStart: string;
  workEnd: string;
  // fitness
  preferredWorkout: TimeBucket;
  // diet + fitness
  bodyweight: string;
  idealWeight: string;
  // diet
  calorieTarget: string;
  dietaryPrefs: string[];
  // sleep
  sleepTargetHours: string;
  typicalBedtime: string;
  // learning
  weeklyStudyHours: string;
  studyTimeBucket: TimeBucket;
  studySubject: string;
  // career
  weeklyCareerHours: string;
  careerFocus: string;
  // mental
  mindfulnessFrequency: "daily" | "few_weekly" | "weekly" | "";
  mindfulnessTime: TimeBucket;
  // shared
  weeklySchedule: Record<DayKey, ScheduleBlock[]>;
  breakers: string[];
  peakTimes: string[];
  triedBefore: string;
}

type DayKey = "MO" | "TU" | "WE" | "TH" | "FR" | "SA" | "SU";

const DAY_ORDER: DayKey[] = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"];
const DAY_LABEL: Record<DayKey, string> = {
  MO: "Monday", TU: "Tuesday", WE: "Wednesday", TH: "Thursday",
  FR: "Friday", SA: "Saturday", SU: "Sunday",
};

const INITIAL: FormState = {
  domains: [],
  difficulty: {},
  goalsFreetext: {},
  wakeTime: "07:00",
  workStart: "09:30",
  workEnd: "18:00",
  preferredWorkout: "",
  bodyweight: "",
  idealWeight: "",
  calorieTarget: "",
  dietaryPrefs: [],
  sleepTargetHours: "",
  typicalBedtime: "23:00",
  weeklyStudyHours: "",
  studyTimeBucket: "",
  studySubject: "",
  weeklyCareerHours: "",
  careerFocus: "",
  mindfulnessFrequency: "",
  mindfulnessTime: "",
  weeklySchedule: { MO: [], TU: [], WE: [], TH: [], FR: [], SA: [], SU: [] },
  breakers: [],
  peakTimes: [],
  triedBefore: "",
};

export default function OnboardingPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>(1);
  const [s, setS] = useState<FormState>(INITIAL);
  const [submitting, setSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState<OnboardingResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const next = (n: Step) => setStep(n);
  const update = <K extends keyof FormState>(k: K, v: FormState[K]) =>
    setS((prev) => ({ ...prev, [k]: v }));

  async function handleSubmit() {
    setSubmitting(true);
    setError(null);
    const computedCalories =
      s.calorieTarget
        ? Number(s.calorieTarget)
        : (s.idealWeight && s.bodyweight
            ? estimateCalorieTarget(Number(s.bodyweight), Number(s.idealWeight))
            : null);
    const enrichedGoals = buildEnrichedGoals(s);
    const payload: OnboardingPayload = {
      domains: s.domains,
      difficulty: Object.fromEntries(
        s.domains.map((d) => [d, s.difficulty[d] ?? "medium"]),
      ) as Partial<Record<Domain, Difficulty>>,
      reality: {
        wake_time: s.wakeTime || null,
        work_hours: s.workStart && s.workEnd
          ? { start: s.workStart, end: s.workEnd }
          : null,
        ideal_weight_kg: s.idealWeight ? Number(s.idealWeight) : null,
        preferred_workout_bucket: s.preferredWorkout || null,
        bodyweight_kg: s.bodyweight ? Number(s.bodyweight) : null,
        calorie_target: computedCalories,
        fixed_commitments: parseWeeklySchedule(s.weeklySchedule),
      },
      past_behavior: {
        breakers: s.breakers,
        peak_times: s.peakTimes,
        tried_before: s.triedBefore || null,
      },
      goals_freetext: enrichedGoals,
    };
    try {
      const resp = await submitOnboarding(payload);
      setSubmitted(resp);
      next(4);
    } catch (e) {
      setError(e instanceof AroApiError ? `${e.body.title}: ${e.body.detail ?? ""}` : String(e));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleAccept() {
    if (!submitted) return;
    setSubmitting(true);
    try {
      if (submitted.preview_plan?.plan_id) {
        await acceptPlan(submitted.preview_plan.plan_id, { alternative_index: 0 });
      }
      router.push("/today");
    } catch (e) {
      setError(e instanceof AroApiError ? e.body.title : String(e));
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-4">
      <Header step={step} />
      {error && <ErrorBanner title="Something went wrong" detail={error} />}

      {step === 1 && (
        <Step1Domains s={s} update={update} onNext={() => next(1.5)} />
      )}
      {step === 1.5 && (
        <Step15Difficulty s={s} update={update} onBack={() => next(1)} onNext={() => next(2)} />
      )}
      {step === 2 && (
        <Step2Reality s={s} update={update} onBack={() => next(1.5)} onNext={() => next(3)} />
      )}
      {step === 3 && !submitting && (
        <Step3Past
          s={s}
          update={update}
          onBack={() => next(2)}
          onSubmit={handleSubmit}
          submitting={submitting}
        />
      )}
      {step === 3 && submitting && <BuildingPlanLoader />}
      {step === 4 && submitted && (
        <Step4Preview
          plan={submitted.preview_plan}
          onAccept={handleAccept}
          submitting={submitting}
        />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Header
// ---------------------------------------------------------------------------

function Header({ step }: { step: Step }) {
  const labels: Record<Step, string> = {
    1: "What do you want to improve?",
    1.5: "How strict should we be?",
    2: "Your reality",
    3: "Past behavior",
    4: "Plan preview",
  };
  const totalSteps = 5;
  const idx = ({ 1: 1, 1.5: 2, 2: 3, 3: 4, 4: 5 } as const)[step];
  return (
    <div className="space-y-2.5">
      <div className="flex items-center gap-1.5" aria-hidden>
        {Array.from({ length: totalSteps }, (_, i) => (
          <span
            key={i}
            className={`h-1.5 flex-1 rounded-full transition-colors ${
              i + 1 <= idx ? "bg-brand-700" : "bg-cream-300"
            }`}
          />
        ))}
      </div>
      <div className="space-y-1">
        <p className="tabular text-xs uppercase tracking-wider font-semibold text-brand-700">
          Step {idx} of {totalSteps}
        </p>
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">{labels[step]}</h1>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Step 1 — Domains
// ---------------------------------------------------------------------------

function Step1Domains({
  s, update, onNext,
}: {
  s: FormState;
  update: <K extends keyof FormState>(k: K, v: FormState[K]) => void;
  onNext: () => void;
}) {
  function toggle(d: Domain) {
    const has = s.domains.includes(d);
    update("domains", has ? s.domains.filter((x) => x !== d) : [...s.domains, d]);
  }

  const overCap = s.domains.length > 4;

  return (
    <Card>
      <p className="text-sm text-cocoa-700">
        Pick up to 4–5 areas. You can change these later.
      </p>
      <div className="mt-3 grid grid-cols-2 gap-2">
        {ALL_DOMAINS.map((d) => (
          <Toggle
            key={d.id}
            selected={s.domains.includes(d.id)}
            onClick={() => toggle(d.id)}
            className="!justify-start !text-left"
          >
            {d.label}
          </Toggle>
        ))}
      </div>

      {s.domains.length > 0 && (
        <div className="mt-4 space-y-2">
          <p className="text-xs font-medium text-cocoa-700">What&apos;s the goal? (optional)</p>
          {s.domains.map((d) => (
            <input
              key={d}
              value={s.goalsFreetext[d] ?? ""}
              onChange={(e) =>
                update("goalsFreetext", { ...s.goalsFreetext, [d]: e.target.value })
              }
              placeholder={`${labelFor(d)} → e.g. ${exampleFor(d)}`}
              className="w-full rounded-2xl border border-taupe-300 bg-cream-50 px-4 py-2.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
            />
          ))}
        </div>
      )}

      {overCap && (
        <p className="mt-3 text-xs text-brand-700">
          Each domain you add becomes harder to sustain.
        </p>
      )}

      <div className="mt-5 flex justify-end">
        <Button onClick={onNext} disabled={s.domains.length === 0}>Continue</Button>
      </div>
    </Card>
  );
}

function labelFor(d: Domain) {
  return ALL_DOMAINS.find((x) => x.id === d)!.label;
}
function exampleFor(d: Domain): string {
  return ({
    fitness: "Run 3× a week",
    diet: "Hit protein target",
    learning: "Finish course X",
    sleep: "7.5h consistently",
    career: "Ship one project",
    mental: "Daily 10-min meditation",
  } as Record<Domain, string>)[d];
}

// ---------------------------------------------------------------------------
// Step 1.5 — Difficulty
// ---------------------------------------------------------------------------

function Step15Difficulty({
  s, update, onBack, onNext,
}: {
  s: FormState;
  update: <K extends keyof FormState>(k: K, v: FormState[K]) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  function set(d: Domain, v: Difficulty) {
    update("difficulty", { ...s.difficulty, [d]: v });
  }
  return (
    <Card>
      <p className="text-sm text-cocoa-700">
        Default is Medium. Easy softens penalties; Hard amplifies them.
      </p>
      <div className="mt-3 space-y-4">
        {s.domains.map((d) => {
          const cur = s.difficulty[d] ?? "medium";
          return (
            <div key={d}>
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-medium text-cocoa-900">{labelFor(d)}</p>
                <div className="flex gap-1">
                  {(["easy", "medium", "hard"] as Difficulty[]).map((opt) => (
                    <Chip
                      key={opt}
                      selected={cur === opt}
                      onClick={() => set(d, opt)}
                      className="capitalize"
                    >
                      {opt}
                    </Chip>
                  ))}
                </div>
              </div>
              <p className="mt-1 text-xs text-cocoa-500">{DIFFICULTY_COPY[cur]}</p>
            </div>
          );
        })}
      </div>
      <div className="mt-5 flex justify-between">
        <Button variant="ghost" onClick={onBack}>Back</Button>
        <Button onClick={onNext}>Continue</Button>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Step 2 — Reality (constraints, not aspirations)
// ---------------------------------------------------------------------------

function Step2Reality({
  s, update, onBack, onNext,
}: {
  s: FormState;
  update: <K extends keyof FormState>(k: K, v: FormState[K]) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  return (
    <Card>
      <p className="text-sm text-cocoa-700">
        Constraints, not aspirations. What&apos;s actually fixed?
      </p>

      <div className="mt-3 space-y-3">
        <Field label="Wake-up time">
          <TimeInput value={s.wakeTime} onChange={(v) => update("wakeTime", v)} />
        </Field>

        <Field label="Work / study hours (include travel)">
          <div className="flex flex-wrap items-center gap-2">
            <TimeInput value={s.workStart} onChange={(v) => update("workStart", v)} />
            <span className="text-xs text-cocoa-500">to</span>
            <TimeInput value={s.workEnd} onChange={(v) => update("workEnd", v)} />
          </div>
          <p className="mt-1 text-[11px] text-cocoa-500">
            Include commute / travel time in this window. The planner won&apos;t schedule personal blocks
            inside it.
          </p>
        </Field>

        {s.domains.includes("fitness") && (
          <Field label="Preferred workout time (optional)">
            <div className="flex gap-2">
              {(["morning", "midday", "evening"] as const).map((b) => (
                <Chip
                  key={b}
                  selected={s.preferredWorkout === b}
                  onClick={() =>
                    update("preferredWorkout", s.preferredWorkout === b ? "" : b)
                  }
                  className="flex-1 capitalize"
                >
                  {b}
                </Chip>
              ))}
            </div>
          </Field>
        )}

        {(s.domains.includes("diet") || s.domains.includes("fitness")) && (
          <>
            <div className="grid grid-cols-3 gap-2">
              <Field label="Bodyweight (kg)">
                <input
                  type="number" inputMode="decimal"
                  value={s.bodyweight}
                  onChange={(e) => update("bodyweight", e.target.value)}
                  className={FIELD_INPUT_TABULAR_CLS}
                  placeholder="—"
                />
              </Field>
              <Field label="Ideal weight (kg)">
                <input
                  type="number" inputMode="decimal"
                  value={s.idealWeight}
                  onChange={(e) => update("idealWeight", e.target.value)}
                  className={FIELD_INPUT_TABULAR_CLS}
                  placeholder="—"
                />
              </Field>
              {s.domains.includes("diet") && (
                <Field label="Calorie target">
                  <input
                    type="number" inputMode="numeric"
                    value={s.calorieTarget}
                    onChange={(e) => update("calorieTarget", e.target.value)}
                    className={FIELD_INPUT_TABULAR_CLS}
                    placeholder={
                      s.bodyweight && s.idealWeight
                        ? `~${estimateCalorieTarget(Number(s.bodyweight), Number(s.idealWeight))}`
                        : "—"
                    }
                  />
                </Field>
              )}
            </div>
            {s.domains.includes("diet") && s.bodyweight && s.idealWeight && !s.calorieTarget && (
              <p className="-mt-1 text-[11px] text-cocoa-500">
                Leave calorie target blank to use the estimate from your ideal weight.
              </p>
            )}
          </>
        )}

        {s.domains.includes("diet") && (
          <Field label="Dietary preferences (optional)">
            <ChipPicker
              label=""
              options={DIETARY_CHIPS}
              value={s.dietaryPrefs}
              onToggle={(v) => update(
                "dietaryPrefs",
                s.dietaryPrefs.includes(v)
                  ? s.dietaryPrefs.filter((x) => x !== v)
                  : [...s.dietaryPrefs, v],
              )}
            />
          </Field>
        )}

        {s.domains.includes("sleep") && (
          <div className="grid grid-cols-2 gap-2">
            <Field label="Sleep target (hours/night)">
              <input
                type="number" inputMode="decimal" min={4} max={12} step={0.5}
                value={s.sleepTargetHours}
                onChange={(e) => update("sleepTargetHours", e.target.value)}
                placeholder="7.5"
                className={FIELD_INPUT_TABULAR_CLS}
              />
            </Field>
            <Field label="Typical bedtime">
              <TimeInput value={s.typicalBedtime} onChange={(v) => update("typicalBedtime", v)} />
            </Field>
          </div>
        )}

        {s.domains.includes("learning") && (
          <>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Study hours / week">
                <input
                  type="number" inputMode="numeric" min={0} max={80}
                  value={s.weeklyStudyHours}
                  onChange={(e) => update("weeklyStudyHours", e.target.value)}
                  placeholder="6"
                  className={FIELD_INPUT_TABULAR_CLS}
                />
              </Field>
              <Field label="Preferred study time">
                <div className="flex gap-1">
                  {(["morning", "midday", "evening"] as const).map((b) => (
                    <Chip
                      key={b}
                      selected={s.studyTimeBucket === b}
                      onClick={() => update("studyTimeBucket", s.studyTimeBucket === b ? "" : b)}
                      className="flex-1 capitalize"
                    >
                      {b}
                    </Chip>
                  ))}
                </div>
              </Field>
            </div>
            <Field label="What are you studying? (optional)">
              <input
                value={s.studySubject}
                onChange={(e) => update("studySubject", e.target.value)}
                placeholder="e.g. system design, Spanish, calculus"
                className={FIELD_INPUT_CLS}
              />
            </Field>
          </>
        )}

        {s.domains.includes("career") && (
          <>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Career hours / week">
                <input
                  type="number" inputMode="numeric" min={0} max={40}
                  value={s.weeklyCareerHours}
                  onChange={(e) => update("weeklyCareerHours", e.target.value)}
                  placeholder="4"
                  className={FIELD_INPUT_TABULAR_CLS}
                />
              </Field>
              <Field label="Focus area">
                <input
                  value={s.careerFocus}
                  onChange={(e) => update("careerFocus", e.target.value)}
                  placeholder="e.g. job search, side project"
                  className={FIELD_INPUT_CLS}
                />
              </Field>
            </div>
          </>
        )}

        {s.domains.includes("mental") && (
          <div className="grid grid-cols-2 gap-2">
            <Field label="Mindfulness frequency">
              <div className="flex flex-col gap-1">
                {([
                  ["daily", "Daily"],
                  ["few_weekly", "A few times a week"],
                  ["weekly", "Weekly"],
                ] as const).map(([id, label]) => (
                  <Chip
                    key={id}
                    selected={s.mindfulnessFrequency === id}
                    onClick={() => update(
                      "mindfulnessFrequency",
                      s.mindfulnessFrequency === id ? "" : id,
                    )}
                  >
                    {label}
                  </Chip>
                ))}
              </div>
            </Field>
            <Field label="Preferred time">
              <div className="flex flex-col gap-1">
                {(["morning", "midday", "evening"] as const).map((b) => (
                  <Chip
                    key={b}
                    selected={s.mindfulnessTime === b}
                    onClick={() => update("mindfulnessTime", s.mindfulnessTime === b ? "" : b)}
                    className="capitalize"
                  >
                    {b}
                  </Chip>
                ))}
              </div>
            </Field>
          </div>
        )}

        <WeeklyScheduleEditor
          value={s.weeklySchedule}
          onChange={(v) => update("weeklySchedule", v)}
        />
      </div>

      <div className="mt-5 flex justify-between">
        <Button variant="ghost" onClick={onBack}>Back</Button>
        <Button onClick={onNext}>Continue</Button>
      </div>
    </Card>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-cocoa-700">{label}</span>
      {children}
    </label>
  );
}

function TimeInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <input
      type="time"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="tabular rounded-2xl border border-taupe-300 bg-cream-50 px-3 py-2 text-sm text-cocoa-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
    />
  );
}

// Tailwind class shared by the inline numeric/text inputs sprinkled through
// the reality + past-behavior steps.
const FIELD_INPUT_CLS =
  "w-full rounded-2xl border border-taupe-300 bg-cream-50 px-4 py-2.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30";
const FIELD_INPUT_TABULAR_CLS = FIELD_INPUT_CLS + " tabular";

// Convert structured per-day blocks into the API's flat commitments array.
function parseWeeklySchedule(
  ws: Record<DayKey, ScheduleBlock[]>,
): Array<{ label: string; rrule: string; start: string; end: string }> {
  const out: Array<{ label: string; rrule: string; start: string; end: string }> = [];
  for (const day of DAY_ORDER) {
    for (const blk of ws[day] || []) {
      const label = (blk.label || "").trim();
      if (!label || !blk.from || !blk.to) continue;
      out.push({
        label,
        rrule: `FREQ=WEEKLY;BYDAY=${day}`,
        start: blk.from,
        end: blk.to,
      });
    }
  }
  return out;
}

// Rough calorie target — Mifflin-St Jeor is overkill without age/sex/height.
// Use a simple kcal/kg multiplier band: maintain at 30 kcal/kg of ideal weight,
// nudge ±300 kcal toward the goal direction relative to current bodyweight.
function estimateCalorieTarget(bodyKg: number, idealKg: number): number {
  if (!bodyKg || !idealKg) return 0;
  const maintain = Math.round(idealKg * 30);
  if (bodyKg > idealKg + 1) return Math.max(1200, maintain - 300); // cut
  if (bodyKg < idealKg - 1) return maintain + 300;                  // bulk
  return maintain;
}

function WeeklyScheduleEditor({
  value, onChange,
}: {
  value: Record<DayKey, ScheduleBlock[]>;
  onChange: (v: Record<DayKey, ScheduleBlock[]>) => void;
}) {
  function addBlock(day: DayKey) {
    onChange({
      ...value,
      [day]: [...(value[day] || []), { from: "18:00", to: "19:00", label: "" }],
    });
  }
  function updateBlock(day: DayKey, idx: number, patch: Partial<ScheduleBlock>) {
    const list = (value[day] || []).map((b, i) => (i === idx ? { ...b, ...patch } : b));
    onChange({ ...value, [day]: list });
  }
  function removeBlock(day: DayKey, idx: number) {
    onChange({ ...value, [day]: (value[day] || []).filter((_, i) => i !== idx) });
  }
  return (
    <div>
      <p className="mb-1 text-xs font-medium text-cocoa-700">Weekly schedule</p>
      <p className="mb-2 text-[11px] text-cocoa-500">
        Add recurring blocks per day (gym, classes, etc.). The planner respects them as fixed
        commitments.
      </p>
      <div className="space-y-2">
        {DAY_ORDER.map((day) => {
          const blocks = value[day] || [];
          return (
            <div key={day} className="rounded-2xl border border-cream-300 bg-cream-50 p-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-cocoa-900">{DAY_LABEL[day]}</span>
                <Chip onClick={() => addBlock(day)}>+ Add</Chip>
              </div>
              {blocks.length === 0 && (
                <p className="mt-1.5 text-[11px] text-cocoa-400">No blocks for {DAY_LABEL[day]}.</p>
              )}
              <div className="mt-2 space-y-1.5">
                {blocks.map((b, i) => (
                  <div key={i} className="flex flex-wrap items-center gap-1.5">
                    <TimeInput
                      value={b.from}
                      onChange={(v) => updateBlock(day, i, { from: v })}
                    />
                    <span className="text-[11px] text-cocoa-500">to</span>
                    <TimeInput
                      value={b.to}
                      onChange={(v) => updateBlock(day, i, { to: v })}
                    />
                    <input
                      value={b.label}
                      onChange={(e) => updateBlock(day, i, { label: e.target.value })}
                      placeholder="e.g. gym"
                      className="min-w-0 flex-1 rounded-xl border border-taupe-300 bg-cream-50 px-3 py-1.5 text-xs text-cocoa-900 placeholder:text-cocoa-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                    />
                    <button
                      type="button"
                      onClick={() => removeBlock(day, i)}
                      aria-label="Remove block"
                      className="rounded-full px-2 py-1 text-xs text-cocoa-500 transition-colors hover:bg-brand-100 hover:text-brand-700"
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Step 3 — Past behavior
// ---------------------------------------------------------------------------

const BASE_BREAKER_CHIPS = ["late meetings", "low motivation", "travel", "weekends"];
const DOMAIN_BREAKER_CHIPS: Record<Domain, string[]> = {
  fitness: ["soreness", "gym closed", "bad weather", "low energy"],
  diet: ["stress eating", "no groceries", "social meals", "late hunger"],
  sleep: ["late nights", "anxiety", "screens late", "caffeine late"],
  learning: ["deadline spikes", "context switching", "tired evenings"],
  career: ["interview stress", "burnout", "job-search fatigue"],
  mental: ["loneliness", "doomscrolling", "overstimulation"],
};
const PEAK_CHIPS = ["morning", "midday", "afternoon", "evening", "late night"];

const DIETARY_CHIPS = ["vegetarian", "vegan", "halal", "kosher", "gluten-free", "lactose-free", "keto", "high-protein"];

const MINDFULNESS_FREQ_LABEL: Record<"daily" | "few_weekly" | "weekly", string> = {
  daily: "daily",
  few_weekly: "a few times a week",
  weekly: "weekly",
};

function buildEnrichedGoals(s: FormState): Partial<Record<Domain, string>> {
  const out: Partial<Record<Domain, string>> = {};
  for (const d of s.domains) {
    const base = (s.goalsFreetext[d] || "").trim();
    const extras: string[] = [];
    if (d === "sleep") {
      if (s.sleepTargetHours) extras.push(`target ${s.sleepTargetHours}h/night`);
      if (s.typicalBedtime) extras.push(`typical bedtime ${s.typicalBedtime}`);
    } else if (d === "learning") {
      if (s.weeklyStudyHours) extras.push(`${s.weeklyStudyHours} study hours/week`);
      if (s.studyTimeBucket) extras.push(`prefers ${s.studyTimeBucket}`);
      if (s.studySubject) extras.push(`subject: ${s.studySubject.trim()}`);
    } else if (d === "career") {
      if (s.weeklyCareerHours) extras.push(`${s.weeklyCareerHours} career hours/week`);
      if (s.careerFocus) extras.push(`focus: ${s.careerFocus.trim()}`);
    } else if (d === "mental") {
      if (s.mindfulnessFrequency) extras.push(`${MINDFULNESS_FREQ_LABEL[s.mindfulnessFrequency]} mindfulness`);
      if (s.mindfulnessTime) extras.push(`prefers ${s.mindfulnessTime}`);
    } else if (d === "diet") {
      if (s.dietaryPrefs.length > 0) extras.push(`dietary: ${s.dietaryPrefs.join(", ")}`);
    } else if (d === "fitness") {
      if (s.preferredWorkout) extras.push(`prefers ${s.preferredWorkout} workouts`);
    }
    const combined = [base, extras.length > 0 ? `[${extras.join("; ")}]` : ""]
      .filter(Boolean).join(" ").trim();
    if (combined) out[d] = combined;
  }
  return out;
}

function domainBreakerChips(domains: Domain[]): string[] {
  const dedup = new Set<string>(BASE_BREAKER_CHIPS);
  for (const d of domains) {
    for (const c of DOMAIN_BREAKER_CHIPS[d] || []) dedup.add(c);
  }
  return Array.from(dedup);
}

function triedBeforePlaceholder(domains: Domain[]): string {
  if (domains.includes("fitness")) return "e.g. couch-to-5k, gym membership lapsed";
  if (domains.includes("diet")) return "e.g. tried keto, struggled with social meals";
  if (domains.includes("sleep")) return "e.g. tried melatonin, no screen rule";
  if (domains.includes("learning")) return "e.g. enrolled in course X, finished 30%";
  if (domains.includes("career")) return "e.g. cold-applied for 2 months";
  if (domains.includes("mental")) return "e.g. tried Headspace, lasted 2 weeks";
  return "e.g. Habitica, never stuck";
}

function Step3Past({
  s, update, onBack, onSubmit, submitting,
}: {
  s: FormState;
  update: <K extends keyof FormState>(k: K, v: FormState[K]) => void;
  onBack: () => void;
  onSubmit: () => void;
  submitting: boolean;
}) {
  function toggleChip(field: "breakers" | "peakTimes", v: string) {
    const cur = s[field];
    const next = cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v];
    update(field, next);
  }
  return (
    <Card>
      <p className="text-sm text-cocoa-700">
        Helps us learn faster. Skippable, but it bootstraps day-1 decisions.
      </p>

      <div className="mt-3 space-y-4">
        <ChipPicker
          label="What usually breaks your routine?"
          options={domainBreakerChips(s.domains)}
          value={s.breakers}
          onToggle={(v) => toggleChip("breakers", v)}
        />
        <ChipPicker
          label="When do you feel most productive?"
          options={PEAK_CHIPS}
          value={s.peakTimes}
          onToggle={(v) => toggleChip("peakTimes", v)}
        />
        <Textarea
          label="What have you tried before?"
          value={s.triedBefore}
          onChange={(e) => update("triedBefore", e.target.value)}
          rows={3}
          placeholder={triedBeforePlaceholder(s.domains)}
        />
      </div>

      <div className="mt-5 flex justify-between">
        <Button variant="ghost" onClick={onBack} disabled={submitting}>Back</Button>
        <Button onClick={onSubmit} disabled={submitting}>
          {submitting ? "Building plan…" : "Build my plan"}
        </Button>
      </div>
    </Card>
  );
}

function ChipPicker({
  label, options, value, onToggle,
}: {
  label: string;
  options: string[];
  value: string[];
  onToggle: (v: string) => void;
}) {
  return (
    <div>
      {label && <p className="mb-1.5 text-xs font-medium text-cocoa-700">{label}</p>}
      <div className="flex flex-wrap gap-1.5">
        {options.map((opt) => (
          <Chip key={opt} selected={value.includes(opt)} onClick={() => onToggle(opt)}>
            {opt}
          </Chip>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Step 4 — Preview plan
// ---------------------------------------------------------------------------

function BuildingPlanLoader() {
  return (
    <Card>
      <div className="flex items-center gap-3">
        <span
          className="inline-block h-6 w-6 animate-spin rounded-full border-2 border-cream-300 border-t-brand-700"
          aria-label="loading"
        />
        <div>
          <CardTitle>Generating your starter plan</CardTitle>
          <p className="mt-1 text-sm text-cocoa-700">
            The Planner is laying out tomorrow around your work hours, sleep, and goals.
            This usually takes 20–60 seconds.
          </p>
        </div>
      </div>
    </Card>
  );
}

function durationMin(start: string, end: string): number {
  const s = new Date(start);
  const e = new Date(end);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return 0;
  return Math.round((e.getTime() - s.getTime()) / 60000);
}

type DetailedBlock = PlanBlock & {
  title?: string | null;
  intensity?: string | null;
  reason?: string | null;
  tags?: string[] | null;
};

function Step4Preview({
  plan, onAccept, submitting,
}: {
  plan: { plan_id: string; status?: string; blocks?: PlanBlock[]; decisions?: { reason: string }[] } | null;
  onAccept: () => void;
  submitting: boolean;
}) {
  const [openBlock, setOpenBlock] = useState<PlanBlock | null>(null);
  if (!plan) {
    return (
      <Card>
        <CardTitle>Plan not ready</CardTitle>
        <p className="mt-2 text-sm text-cocoa-700">
          We saved your profile, but couldn&apos;t generate a preview plan. You can continue and we&apos;ll
          build today&apos;s plan from your dashboard.
        </p>
        <div className="mt-5 flex justify-end">
          <Button onClick={onAccept} disabled={submitting}>
            {submitting ? "Saving…" : "Continue"}
          </Button>
        </div>
      </Card>
    );
  }
  const blocks = (plan.blocks ?? []) as DetailedBlock[];
  const risk = plan.decisions?.[0]?.reason;
  return (
    <Card>
      <CardTitle>Here&apos;s your initial plan</CardTitle>
      <p className="mt-1 text-xs text-cocoa-500">
        {blocks.length} block{blocks.length === 1 ? "" : "s"} scheduled. Tap Accept to lock it in
        and move to your daily view.
      </p>
      <ul className="mt-3 space-y-2">
        {blocks.map((b) => {
          const mins = durationMin(b.start, b.end);
          return (
            <li
              key={b.block_id}
              role="button"
              tabIndex={0}
              onClick={() => setOpenBlock(b)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpenBlock(b); }
              }}
              className="cursor-pointer rounded-2xl border border-cream-300 bg-cream-100 p-3.5 transition hover:border-taupe-300 hover:shadow-sm hover:shadow-brand-900/[0.04]"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-sm font-medium capitalize text-cocoa-900">
                    {b.title || b.kind.replace(/_/g, " ")}
                  </p>
                  <p className="tabular mt-0.5 text-xs text-cocoa-500">
                    {fmtTimeRangeShort(b.start, b.end)}
                    {mins > 0 && <span className="ml-1 text-cocoa-400">· {mins} min</span>}
                  </p>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  <Pill tone="info">{b.kind.replace(/_/g, " ")}</Pill>
                  {b.intensity && (
                    <span className="text-[10px] uppercase tracking-wider text-cocoa-500">
                      {b.intensity}
                    </span>
                  )}
                </div>
              </div>
              {b.reason && (
                <div className="mt-2">
                  <ReasonLine>{b.reason}</ReasonLine>
                </div>
              )}
              {b.tags && b.tags.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1">
                  {b.tags.map((t) => (
                    <span key={t} className="rounded-full bg-cream-200 px-2 py-0.5 text-[10px] text-cocoa-700">
                      {t}
                    </span>
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <BlockDetailsSheet
        block={openBlock}
        open={!!openBlock}
        onClose={() => setOpenBlock(null)}
        mode="preview"
      />
      {risk && (
        <div className="mt-3 rounded-2xl border border-brand-200 bg-brand-50 p-3">
          <p className="text-xs font-medium text-brand-900">⚠ Potential risk</p>
          <ReasonLine>{risk}</ReasonLine>
        </div>
      )}
      <p className="mt-3 text-[11px] text-cocoa-500">
        Tap any block to see the planner&apos;s reasoning. You can accept the plan and adjust individual
        blocks later from the Today view.
      </p>
      <div className="mt-4 flex justify-end">
        <Button onClick={onAccept} disabled={submitting}>
          {submitting ? "Saving…" : "Accept"}
        </Button>
      </div>
    </Card>
  );
}
