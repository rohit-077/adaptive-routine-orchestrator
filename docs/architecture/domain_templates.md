# Adaptive Routine Orchestrator (ARO) — Domain Templates

> The 6 domains a user selects during onboarding (Fitness / Diet / Learning / Sleep / Career / Mental).
> Each template defines: default goals, default constraints, **rules** (hard / soft / preferences), tips, seed behavioural patterns (cold-start), block kinds, typical conflicts, and Planner hints.
> Used by: Onboarding Screen 1, Planner Agent scaffolding, Constraint Agent validation, Reflection Agent cold-start, Execution Agent tip selection.

---

## 0. Template Schema (same shape for every domain)

```yaml
domain:
  id: str                       # "fitness" | "diet" | "learning" | "sleep" | "career" | "mental"
  label: str                    # user-facing name
  icon: str                     # emoji or icon ref
  default_goal:
    title: str
    horizon: enum               # day | week | month | quarter
    success_metric: str
    priority_default: int       # 1..5
  default_constraints: list[Constraint]   # structural machine-readable specs
                                          # (sleep window, calendar source, budget cap)
  rules:                        # opinionated rule catalogue — see §11
    hard:        list[Rule]     # template-locked, blocking. User CANNOT disable.
    soft:        list[Rule]     # warned + Negotiator may trade off. User CAN disable.
    preferences: list[Rule]     # Planner-only signal; no violations emitted. User CAN disable.
  tips: list[Tip]               # rotated 1/day as "tip of the day" — see §12
  block_kinds: list[str]        # values emitted into Plan.Block.kind
  planner_hints:
    preferred_times: list       # time buckets with score
    typical_duration_min: [int, int]
    min_spacing_hours: int      # gap from similar block
    dependencies: list          # other domains this interacts with
  seed_patterns: list[Pattern]  # cold-start priors for Reflection Agent
  demo_goal_examples: list[str] # for onboarding placeholder chips

# Sub-schemas
Rule:
  id: str                       # stable; survives template version bumps
  text: str                     # user-facing, imperative
  rationale: str                # one-line why
  enforcement:                  # how Constraint Agent checks it
    kind: enum                  # time_window | spacing | forbid_kind | forbid_tag | custom
    spec: dict | null           # machine-readable; null = advisory-only

  # NOTE: scoring numerics (base_penalty / weight / severity_function /
  # difficulty_scaling) are NOT stored here. They live in
  # `api/scoring/rules.yaml` joined by `rule_id`, documented in
  # `scoring_system.md §6`. Domain templates own rule semantics;
  # the scoring layer owns the numbers so they can be tuned without
  # churning domain definitions.

Tip:
  id: str
  text: str                     # ≤ 20 words, declarative, neutral tone
  trigger: str | null           # null = eligible any day. else: "post_workout" | "low_energy" |
                                # "streak_3" | "after_skip" | "weekend" | ...
```

Patterns are used only until real user data accumulates (~14 days), then decay out.
Rules and tips are **versioned with the template** and shipped with the app — they don't decay.

---

## 1. Fitness 💪

```yaml
domain:
  id: fitness
  label: Fitness
  icon: "💪"

  default_goal:
    title: "Exercise 3+ times per week"
    horizon: week
    success_metric: "≥ 3 workout blocks completed per 7-day window"
    priority_default: 2

  default_constraints:
    - kind: energy
      spec: { min_level: "medium" }
      hard: false

  rules:
    hard:
      - id: fit_recovery_after_intense
        text: "No back-to-back high-intensity days."
        rationale: "Back-to-back high-intensity days reduce next-day completion and raise injury risk."
        enforcement:
          kind: spacing
          spec: { min_hours_between: 20, kind_match: "exercise", intensity: "high" }
      - id: fit_injury_guard
        text: "Skip or modify the workout if fatigue or soreness is high."
        rationale: "Training through high fatigue compounds into injury and lost weeks."
        enforcement:
          kind: custom
          spec: { signal: "checkin.energy<=2 OR checkin.soreness>=3" }
      - id: fit_min_weekly_sessions
        text: "At least 3 sessions per week."
        rationale: "Below 3 sessions, fitness adaptation stalls."
        enforcement:
          kind: spacing
          spec: { min_per_week: 3, kind: "exercise" }
    soft:
      - id: fit_no_late_workout
        text: "Avoid workouts within 2 hours of sleep."
        rationale: "Late-evening exertion delays sleep onset."
        enforcement:
          kind: time_window
          spec: { forbid_within_hours_before: { ref: "sleep.window_start", hours: 2 }, block_kinds: ["exercise"] }
      - id: fit_post_meal_gap
        text: "Prefer 60–90 minutes after a heavy meal before training."
        rationale: "GI discomfort during exercise → block skipped."
        enforcement:
          kind: spacing
          spec: { min_minutes_after: { kind: "meal", tag: "heavy" }, target_kind: "exercise", minutes: 60 }
      - id: fit_session_duration_cap
        text: "Avoid sessions longer than 90 minutes."
        rationale: "Returns diminish past 90 min; fatigue cost rises sharply."
        enforcement:
          kind: time_window
          spec: { max_minutes: 90, block_kinds: ["exercise"] }
    preferences:
      - id: fit_morning_pref
        text: "Prefer morning training."
        rationale: "Morning workouts have higher historical completion."
        enforcement: { kind: custom, spec: null }
      - id: fit_steps_baseline
        text: "Aim for 6k–10k steps per day."
        rationale: "Daily movement floor for general health."
        enforcement: { kind: custom, spec: null }
      - id: fit_progressive_overload
        text: "Gradual load or rep increase week over week."
        rationale: "Adaptation requires gradual progressive overload."
        enforcement: { kind: custom, spec: null }

  tips:
    - { id: fit_tip_walk, text: "A 10-min walk after meals improves digestion and afternoon energy.", trigger: null }
    - { id: fit_tip_sleep_over_preworkout, text: "Sleep before a workout matters more than any pre-workout snack.", trigger: null }
    - { id: fit_tip_consistency, text: "Three 30-min sessions beat one 90-min session for adherence.", trigger: null }
    - { id: fit_tip_hydrate, text: "Drink 500ml water 30 min before exercising.", trigger: "pre_workout" }
    - { id: fit_tip_skip_recover, text: "One missed workout is data, not a failure. Pick up the next slot.", trigger: "after_skip" }

  block_kinds: [exercise]

  planner_hints:
    preferred_times:
      - { bucket: morning,   score: 0.8 }
      - { bucket: afternoon, score: 0.5 }
      - { bucket: evening,   score: 0.3 }
      - { bucket: night,     score: 0.0 }
    typical_duration_min: [30, 75]
    min_spacing_hours: 20
    dependencies: [sleep, diet, mental]

  seed_patterns:
    - "Workouts scheduled after 20:00 have lower completion than morning workouts."
    - "Back-to-back workout days without rest reduce next-day completion."
    - "Workouts within 1h of a heavy meal (diet domain) get skipped more often."

  demo_goal_examples:
    - "Run 3× a week"
    - "Build strength — gym 4× a week"
    - "10k steps daily"
    - "Recover from injury — mobility only"
```

---

## 2. Diet 🥗

```yaml
domain:
  id: diet
  label: Diet
  icon: "🥗"

  default_goal:
    title: "Eat aligned with body composition goal"
    horizon: week
    success_metric: "≥ 5 of 7 days hit protein + calorie target"
    priority_default: 3

  default_constraints:
    - kind: budget
      spec: { monthly_limit: null }
      hard: true

  rules:
    hard:
      - id: diet_protein_target
        text: "Hit your daily protein target (~1.6–2.2 g/kg)."
        rationale: "Protein floor for satiety, recovery, and lean mass — prerequisite for any fitness goal."
        enforcement:
          kind: custom
          spec: { metric: "protein_g", min_per_day_g_per_kg: [1.6, 2.2] }
      - id: diet_hydration_min
        text: "Drink ~30–40 ml of water per kg of bodyweight each day."
        rationale: "Cognitive performance and energy degrade fast under hydration debt."
        enforcement:
          kind: custom
          spec: { metric: "water_ml", min_per_day_ml_per_kg: [30, 40] }
      - id: diet_calorie_alignment
        text: "Daily intake aligned with goal (cut / maintain / bulk)."
        rationale: "Without calorie alignment, fitness goals stall regardless of training."
        enforcement:
          kind: custom
          spec: { metric: "kcal", target_band_pct: 10, ref: "user.calorie_target" }
    soft:
      - id: diet_limit_ultraprocessed
        text: "Limit ultra-processed and deep-fried food (not zero)."
        rationale: "Inflammatory; correlates with energy crashes and sleep latency."
        enforcement:
          kind: forbid_tag
          spec: { tag: "ultraprocessed", max_per_week: 2, block_kinds: ["meal"] }
      # Note: caffeine timing rule lives on the Sleep domain only (sleep_no_late_caffeine)
      # to avoid duplicating the same physiological constraint across two domains.
      - id: diet_meal_spacing
        text: "Prefer 3–5 hours between main meals."
        rationale: "Stabilises hunger cues; reduces snacking drift."
        enforcement:
          kind: spacing
          spec: { min_hours_between: 3, max_hours_between: 5, kind_match: "meal", tag: "main" }
    preferences:
      - id: diet_home_cooked_bias
        text: "Prefer home-cooked meals."
        rationale: "Better portion + ingredient control vs takeout."
        enforcement: { kind: custom, spec: null }
      - id: diet_fiber_target
        text: "Aim for 25–35 g of fiber per day."
        rationale: "Digestive health and satiety."
        enforcement: { kind: custom, spec: null }
      - id: diet_consistent_meal_times
        text: "Stable eating schedule day to day."
        rationale: "Improves circadian alignment and metabolic stability."
        enforcement: { kind: custom, spec: null }

  tips:
    - { id: diet_tip_water_before, text: "Drink a glass of water before each meal — reduces overeating.", trigger: null }
    - { id: diet_tip_protein_first, text: "Eat protein first in a mixed meal — better satiety, smaller glucose spike.", trigger: null }
    - { id: diet_tip_prep_weekend, text: "Sunday meal prep raises weekday meal adherence by ~30%.", trigger: "weekend" }
    - { id: diet_tip_walk_after, text: "A 10-min walk after dinner blunts the post-meal glucose spike.", trigger: null }
    - { id: diet_tip_sleep_hunger, text: "Poor sleep raises hunger hormones the next day. Defend your sleep window.", trigger: "low_energy" }

  block_kinds: [meal, meal_prep, grocery]

  planner_hints:
    preferred_times:
      breakfast: { window: "07:00-09:30", required: true }
      lunch:     { window: "12:00-14:00", required: true }
      dinner:    { window: "18:30-20:30", required: true }
    typical_duration_min: [20, 45]
    min_spacing_hours: 3
    dependencies: [fitness, sleep, mental]

  seed_patterns:
    - "Skipped breakfasts correlate with afternoon energy crashes → impacts deep-work blocks."
    - "Dinners scheduled after 21:00 lower sleep quality by self-report."
    - "Meal prep on weekends improves weekday meal adherence by ~30%."

  demo_goal_examples:
    - "Hit 120g protein daily"
    - "Cook at home 5 days a week"
    - "Lean cut — sustained calorie deficit"
    - "Cut snacking after 9 PM"
```

---

## 3. Learning 📚

```yaml
domain:
  id: learning
  label: Learning
  icon: "📚"

  default_goal:
    title: "Make daily progress on a defined roadmap"
    horizon: week
    success_metric: "≥ 7 hrs of focused study per week, mapped to roadmap"
    priority_default: 2

  default_constraints:
    - kind: energy
      spec: { min_level: "medium" }
      hard: false

  rules:
    hard:
      - id: learn_daily_minimum
        text: "Minimum 60–90 minutes of focused learning per day."
        rationale: "Below 60 min, ramp-up cost dominates and progress stalls."
        enforcement:
          kind: spacing
          spec: { min_minutes_per_day: 60, block_kinds: ["deep_work","review"] }
      - id: learn_break_between
        text: "At least 10–15 minutes between deep-work blocks."
        rationale: "Consolidation + cognitive recovery."
        enforcement:
          kind: spacing
          spec: { min_minutes_between: 10, block_kinds: ["deep_work","review","shallow"] }
      - id: learn_goal_alignment
        text: "Every learning block must map to the defined roadmap."
        rationale: "Time on study without alignment → drift and zero goal progress."
        enforcement:
          kind: custom
          spec: { require: "block.goal_id NOT NULL AND goal.domain == 'learning'" }
    soft:
      - id: learn_deepwork_cap
        text: "Prefer deep-work sessions ≤ 120 minutes."
        rationale: ">2h continuous focus drops quality and triggers next-day burnout."
        enforcement:
          kind: time_window
          spec: { max_minutes: 120, block_kinds: ["deep_work"] }
      - id: learn_morning_priority
        text: "Schedule the hardest learning block earlier in the day."
        rationale: "Peak cognition window for most users."
        enforcement:
          kind: time_window
          spec: { prefer_before: "12:00", block_kinds: ["deep_work"] }
      - id: learn_distraction_control
        text: "Phone and notifications off during deep work."
        rationale: "Phone interruptions are the highest-frequency failure mode for deep work."
        enforcement: { kind: custom, spec: null }
    preferences:
      - id: learn_active_recall
        text: "Include active recall or testing in each learning session."
        rationale: "Active recall outperforms re-reading for retention."
        enforcement: { kind: custom, spec: null }
      - id: learn_spaced_repetition
        text: "Review fresh material within 24–48 hours."
        rationale: "Captures the spaced-repetition retention sweet spot."
        enforcement: { kind: custom, spec: null }
      - id: learn_single_focus
        text: "One topic per deep-work block."
        rationale: "Context-switching costs ~15 min per switch."
        enforcement: { kind: custom, spec: null }

  tips:
    - { id: learn_tip_recall, text: "Active recall beats re-reading. Close the notes and quiz yourself.", trigger: null }
    - { id: learn_tip_one_topic, text: "One topic per deep-work block. Context-switching is expensive.", trigger: null }
    - { id: learn_tip_teach, text: "Explain the concept aloud — gaps in understanding surface fast.", trigger: null }
    - { id: learn_tip_sleep_consolidate, text: "Sleep consolidates today's learning. Don't trade it for one more chapter.", trigger: "low_energy" }
    - { id: learn_tip_streak, text: "You're on a study streak — the next block is the easiest one to commit to.", trigger: "streak_3" }

  block_kinds: [deep_work, shallow, review]

  planner_hints:
    preferred_times:
      - { bucket: morning,   score: 0.9 }
      - { bucket: afternoon, score: 0.6 }
      - { bucket: evening,   score: 0.5 }
      - { bucket: night,     score: 0.2 }
    typical_duration_min: [60, 120]
    min_spacing_hours: 0
    dependencies: [sleep, fitness, mental]

  seed_patterns:
    - "Deep-work blocks in morning have higher completion than evening."
    - "Back-to-back study sessions >3h without a break trigger burnout next day."
    - "Study right after heavy exercise has lower completion."
    - "Reviewing notes within 24h boosts retention vs cramming."

  demo_goal_examples:
    - "Finish LangGraph course"
    - "Read 1 paper per week"
    - "Build ARO portfolio project"
    - "Prep for system design interview"
```

---

## 4. Sleep 😴

```yaml
domain:
  id: sleep
  label: Sleep
  icon: "😴"

  default_goal:
    title: "Sleep 7+ hours consistently"
    horizon: week
    success_metric: "≥ 7h sleep on ≥ 6 of 7 nights"
    priority_default: 1                      # highest by default

  default_constraints:
    - kind: sleep
      spec: { min_hours: 7, window_start: "23:00", window_end: "07:00" }
      hard: true                             # structural guardrail — Constraint Agent enforces

  rules:
    hard:
      - id: sleep_min_duration
        text: "Minimum 7 hours of sleep."
        rationale: "Sleep debt cascades into every other domain."
        enforcement:
          kind: time_window
          spec: { min_hours: 7, ref: "sleep.window" }
      - id: sleep_consistency
        text: "Sleep and wake within ±30–45 minutes of your target times."
        rationale: "Circadian consistency dominates total hours for sleep quality."
        enforcement:
          kind: time_window
          spec: { variance_minutes_max: 45, ref: "sleep.window_start" }
      - id: sleep_protected
        text: "No plan or routine may cut sleep below the minimum."
        rationale: "Plans that compromise sleep cascade into next-day failure across all domains."
        enforcement:
          kind: custom
          spec: { negotiator_invariant: "alternatives_must_not_reduce_sleep_below_min" }
    soft:
      - id: sleep_no_screens
        text: "Avoid screens 30–60 minutes before bed."
        rationale: "Blue light + cognitive arousal delay sleep onset."
        enforcement:
          kind: time_window
          spec: { forbid_within_hours_before: { ref: "sleep.window_start", hours: 0.75 }, tag: "screen" }
      - id: sleep_winddown_block
        text: "Reserve a 20–30 minute wind-down block before sleep."
        rationale: "Lowers sleep onset latency."
        enforcement:
          kind: time_window
          spec: { required_block: "wind_down", min_minutes: 20, max_minutes: 30, before_ref: "sleep.window_start" }
      - id: sleep_no_late_caffeine
        text: "Avoid caffeine after 14:00."
        rationale: "Caffeine half-life is ~6 hours."
        enforcement:
          kind: time_window
          spec: { forbid_after: "14:00", tag: "caffeine" }
    preferences:
      - id: sleep_morning_light
        text: "Get sunlight within 1 hour of waking."
        rationale: "Anchors the circadian clock."
        enforcement: { kind: custom, spec: null }
      - id: sleep_cool_dark_room
        text: "Cool, dark room. Phone face-down or out of the bedroom."
        rationale: "Environmental fundamentals beat any sleep-tracking gadget."
        enforcement: { kind: custom, spec: null }
      - id: sleep_nap_limit
        text: "Naps under 30 minutes, before 15:00."
        rationale: "Long or late naps compress tonight's sleep window."
        enforcement:
          kind: time_window
          spec: { max_minutes: 30, forbid_after: "15:00", block_kinds: ["nap"] }

  tips:
    - { id: sleep_tip_wake_consistency, text: "A consistent wake time matters more than a consistent bedtime.", trigger: null }
    - { id: sleep_tip_morning_light, text: "10 min of morning sunlight anchors your circadian clock.", trigger: null }
    - { id: sleep_tip_nap_cap, text: "Cap daytime naps at 20 min, before 15:00. Anything longer compresses tonight.", trigger: null }
    - { id: sleep_tip_after_short, text: "Last night was short — protect tonight's window. Skip late commitments.", trigger: "low_energy" }
    - { id: sleep_tip_streak, text: "You've hit your sleep target three nights running. Don't break it for one late episode.", trigger: "streak_3" }

  block_kinds: [sleep, wind_down, nap]

  planner_hints:
    preferred_times:
      wind_down: { bucket: night, score: 1.0 }
      sleep:     { bucket: night, score: 1.0 }
    typical_duration_min: [420, 540]
    min_spacing_hours: 16
    dependencies: [fitness, diet, learning, career, mental]
```

> **Note**: Sleep is the highest-priority domain by default. The Constraint Agent treats sleep-minimum violations as blocking; the Negotiator's invariant `sleep_protected` forbids alternatives that further reduce sleep. This is intentional — sleep debt cascades into every other domain.

```yaml
  seed_patterns:
    - "Late workouts (after 20:00) delay sleep onset by ~30 min."
    - "Late meals (after 21:00) reduce sleep quality self-reports."
    - "Screen-heavy evening work correlates with harder wake-ups next day."

  demo_goal_examples:
    - "Sleep 7.5 hrs every night"
    - "Fix sleep schedule — in bed by 11 PM"
    - "Stop phone in bed"
    - "Wake up at 6 AM consistently"
```

---

## 5. Career 💼

```yaml
domain:
  id: career
  label: Career
  icon: "💼"

  default_goal:
    title: "Ship meaningful work weekly"
    horizon: week
    success_metric: "≥ 1 significant deliverable completed per week"
    priority_default: 2

  default_constraints:
    - kind: fixed_event
      spec: { source: "calendar" }
      hard: true

  rules:
    hard:
      - id: career_deepwork_block
        text: "At least one uninterrupted deep-work block per workday."
        rationale: "Without a protected block, meaningful output collapses."
        enforcement:
          kind: time_window
          spec: { required_block: "deep_work", min_minutes: 60, no_overlap_with: ["meeting"] }
      - id: career_honor_commitments
        text: "No overlap with fixed calendar commitments."
        rationale: "Calendar is the source of truth for fixed events."
        enforcement:
          kind: forbid_kind
          spec: { no_overlap_with: ["meeting","fixed_event"] }
      - id: career_top_task_progress
        text: "Make progress on one high-impact task every workday."
        rationale: "Daily progress on a high-impact task is the leading indicator of weekly output."
        enforcement:
          kind: custom
          spec: { require: "plan.blocks contains >=1 deep_work block tagged top_task=true" }
    soft:
      - id: career_meeting_limit
        text: "Prefer no more than 4 meetings per day."
        rationale: "Above 4 meetings, deep-work output drops sharply."
        enforcement:
          kind: spacing
          spec: { max_per_day: 4, kind: "meeting" }
      - id: career_context_switch_limit
        text: "Avoid excessive task switching across the day."
        rationale: "Each switch costs ~15 minutes of effective focus."
        enforcement:
          kind: spacing
          spec: { max_distinct_kinds_per_day: 4 }
      - id: career_admin_batching
        text: "Batch email and admin into a single block per day."
        rationale: "Reduces context-switching cost."
        enforcement:
          kind: spacing
          spec: { max_per_day: 1, kind: "admin" }
    preferences:
      - id: career_skill_growth
        text: "Reserve weekly time for skill-building."
        rationale: "Compound career growth requires continuous skill investment."
        enforcement: { kind: custom, spec: null }
      - id: career_networking
        text: "At least one networking touchpoint per week."
        rationale: "Compounds slowly; easy to drop and regret later."
        enforcement: { kind: custom, spec: null }
      - id: career_morning_focus
        text: "Schedule deep work before meetings."
        rationale: "Morning meetings cannibalise the highest-leverage focus window."
        enforcement:
          kind: time_window
          spec: { prefer_before: "10:00", block_kinds: ["deep_work"] }

  tips:
    - { id: career_tip_top3, text: "Pick the top 3 tasks before lunch. Long todo lists hide what matters.", trigger: null }
    - { id: career_tip_singletask, text: "Single-task the deep-work block. Context-switching costs ~15 min per switch.", trigger: null }
    - { id: career_tip_friday, text: "Use Fridays for admin, networking, and weekly review — deep-work output is naturally lower.", trigger: "weekend" }
    - { id: career_tip_meeting_agenda, text: "No agenda, no meeting. Decline politely.", trigger: null }
    - { id: career_tip_close_loops, text: "End each day by writing tomorrow's first task. Removes morning friction.", trigger: null }

  block_kinds: [deep_work, shallow, meeting, admin, networking]

  planner_hints:
    preferred_times:
      deep_work: { bucket: morning,   score: 0.9 }
      meetings:  { bucket: afternoon, score: 0.7 }
      admin:     { bucket: afternoon, score: 0.5 }
    typical_duration_min: [60, 180]
    min_spacing_hours: 0
    dependencies: [learning, sleep, mental]

  seed_patterns:
    - "Meetings before 10:00 reduce morning deep-work output."
    - "Fridays have lower deep-work completion — protect for admin/networking."
    - "Context-switching >4 times/day lowers completion on the longest task."

  demo_goal_examples:
    - "Ship 1 feature per sprint"
    - "Get a new job in 3 months"
    - "Build network — 2 calls/week"
    - "Finish Q2 OKRs"
```

---

## 6. Mental / Recovery 🧠

```yaml
domain:
  id: mental
  label: Mental & Recovery
  icon: "🧠"

  default_goal:
    title: "Protect daily mental recovery"
    horizon: week
    success_metric: "≥ 5 of 7 days with offload + mindfulness or reflection logged"
    priority_default: 1                      # tied with Sleep at the top

  default_constraints: []

  rules:
    hard:
      - id: mental_daily_offload
        text: "At least 20–30 minutes of unstructured mental downtime per day."
        rationale: "Without unstructured downtime, cognitive load compounds and quality degrades across all domains."
        enforcement:
          kind: time_window
          spec: { required_block: "mental_offload", min_minutes: 20 }
      - id: mental_overload_guard
        text: "Reduce workload when stress signals are high."
        rationale: "Pushing through high stress raises burnout and physical illness risk."
        enforcement:
          kind: custom
          spec: { signal: "checkin.mood<=2 OR checkin.stress>=3", action: "planner_reduce_load_pct: 30" }
    soft:
      - id: mental_breaks_between_blocks
        text: "Take a short break between intensive blocks."
        rationale: "Micro-recovery between blocks restores attention."
        enforcement:
          kind: spacing
          spec: { min_minutes_between: 5, block_kinds: ["deep_work","meeting"] }
      - id: mental_social_contact
        text: "Maintain at least some human interaction each day."
        rationale: "Isolation correlates with mood decline."
        enforcement:
          kind: custom
          spec: { signal: "no_social_block AND no_logged_social_event_for_24h" }
    preferences:
      - id: mental_mindfulness
        text: "Daily meditation or journaling."
        rationale: "Mindfulness practice improves attention and emotional regulation."
        enforcement: { kind: custom, spec: null }
      - id: mental_low_stimulation_time
        text: "Reserve some time without constant dopamine input."
        rationale: "Constant stimulation flattens reward sensitivity and shortens attention."
        enforcement: { kind: custom, spec: null }
      - id: mental_reflection
        text: "End-of-day reflection."
        rationale: "Consolidates learning and reduces rumination."
        enforcement: { kind: custom, spec: null }

  tips:
    - { id: mental_tip_phoneless_walk, text: "Walk without your phone — most ideas surface in unstructured time.", trigger: null }
    - { id: mental_tip_breath, text: "A 5-minute breath practice resets attention better than a 5-minute scroll.", trigger: null }
    - { id: mental_tip_one_call, text: "One conversation beats an hour of doomscrolling.", trigger: null }
    - { id: mental_tip_name_feeling, text: "Name the feeling — 'I'm anxious about X' — and the spike usually halves.", trigger: "low_energy" }
    - { id: mental_tip_close_day, text: "The day ends when you write tomorrow's first task. Not when the screen closes.", trigger: null }

  block_kinds: [mental_offload, mindfulness, social, reflection]

  planner_hints:
    preferred_times:
      mental_offload: { bucket: evening, score: 0.7 }
      mindfulness:    { bucket: morning, score: 0.7 }
      reflection:     { bucket: night,   score: 0.8 }
    typical_duration_min: [10, 45]
    min_spacing_hours: 0
    dependencies: [sleep, fitness, learning, career]

  seed_patterns:
    - "Days with zero mental-offload blocks have lower next-day completion across all domains."
    - "Reflection within an hour of sleep correlates with faster sleep onset."
    - "Stress check-ins ≥3 predict reduced workout completion the next day."

  demo_goal_examples:
    - "Daily 10-min meditation"
    - "Phone-free hour every evening"
    - "Weekly therapy / journaling"
    - "Protect Sundays for recovery"
```

---

## 7. Cross-Domain Interaction Matrix

Which domain typically constrains which. The Negotiator uses this to rank trade-offs when two domains conflict.

| From ↓ / Affects → | Fitness | Diet | Learning | Sleep | Career | Mental |
|---|---|---|---|---|---|---|
| **Fitness**  | —              | meal timing shifts | post-workout focus dip | late workouts compress sleep | can energize or drain | discharges stress |
| **Diet**     | fuels          | —          | energy for focus       | late meals hurt sleep | lunch/dinner with work | sugar swings affect mood |
| **Learning** | time competes  | can skip meals | — | late study compresses sleep | overlaps work deep-work | cognitive load adds stress |
| **Sleep**    | enables        | regulates appetite | enables focus | — | enables output | regulates mood + stress |
| **Career**   | steals time    | meal skipping | overlaps deep-work | meetings steal sleep | — | primary stress source |
| **Mental**   | recovery → output | appetite regulation | attention restored | mood → sleep quality | sustained output | — |

**Priority tie-break rule**: when two domains conflict and both have equal user-set priority, **Sleep wins**. **Mental** is the second tie-break (after Sleep). Everything else is graded by the user-set priority and Negotiator's ranking algorithm.

---

## 8. Onboarding → Template Mapping

| Onboarding action | Template effect |
|---|---|
| User picks 3+ domains (e.g., Fitness + Learning + Sleep + Mental) | Only those templates load; others ignored |
| User fills "default goal" free text | Overrides `default_goal.title`; keeps structure |
| User sets wake-up time | Overrides `sleep.default_constraints.spec.window_end` (the structural sleep block) |
| User sets preferred workout time | Bumps that bucket's score in `fitness.planner_hints` |
| User answers "what usually breaks your routine?" | Stored as extra `seed_patterns` scoped to user |
| User sets bodyweight + goal | Resolves `diet.protein_target` and `diet.hydration_min` numerics |

---

## 9. Domain Template Lifecycle

```
Day 0        →  Templates loaded as-is. Seed patterns active.
Day 1–13     →  Real user events accumulate. Seed patterns still influence.
Day 14+      →  Reflection Agent switches to user-specific patterns;
                seed patterns decay (weight 0.5).
Day 30+      →  Seed patterns weight → 0. Pure user-derived behaviour model.
```

Decay is implemented in the Reflection Agent by weighting seed patterns against user-specific ones in the retrieval score.

---

## 10. Extensibility

New domains can be added later without schema changes. Candidate next-domain ideas (**not in MVP**):

- **Finance** (track spending vs budget)
- **Relationships** (call parents weekly, date nights — distinct from `mental.mental_social_contact` which is a recovery floor, not a relationship goal)
- **Creative** (writing, music, art — distinct from learning)

Each would follow the schema in §0. MVP stays at 6 domains.

---

## 11. Implementation Notes

- Templates live in `/api/domains/*.yaml` — one file per domain, loaded at boot.
- Validated against a Pydantic `DomainTemplate` model on load. Bad template = boot failure (fail-fast).
- Seed patterns are embedded into Pinecone at first boot under a reserved `user_id = "_seed"` so the Reflection Agent can retrieve them the same way it retrieves user patterns.
- Domain templates are **versioned**. When a template changes, existing users keep their version until they re-onboard or opt in.
- **Rules and tips are not embedded into Pinecone.** They are deterministic catalogues loaded into memory at boot and joined by id at request time. Pinecone is only for behavioural patterns and completions.
- `default_constraints` continues to hold structural machine-readable specs (sleep window, calendar source, budget cap). Opinionated rules live under `rules` only.

---

## 12. Rules: the 3-tier model

Each rule belongs to exactly one of three tiers. Tier determines who enforces it and whether the user can override it.

| Tier | User-toggleable? | Constraint Agent | Planner | Negotiator |
|---|---|---|---|---|
| `hard` | **No** (template-locked) | Emits `severity=3` violation; plan rejected | Treats as inviolable while drafting | Cannot trade off; alternatives must satisfy |
| `soft` | **Yes**, per-rule via `user_rule_overrides` | Emits `severity=1` or `2` (soft_violations) | Uses for scoring; may schedule a soft breach if priorities demand | May trade off when ranking alternatives |
| `preferences` | **Yes**, per-rule | Does **not** emit violations | Uses for ranking ties only; nudge weight | Ignored unless tie-breaking |

**User override flow** (soft + preferences only):
- User toggles a rule off in Settings → row inserted into `user_rule_overrides` (see `data_model.md`).
- Planner receives the rule with `disabled=true` — skipped entirely for both scoring and validation.
- Constraint Agent skips disabled rules when computing violations.
- Disabling a rule is logged and surfaced on the Weekly Review ("you turned off X — this is what changed since").

**Why three tiers, not two**:
- `hard` encodes the orchestrator's opinion about what cannot be compromised (sleep minimum, daily protein floor, daily mental offload).
- `soft` encodes preferences with reasonable opposing views (intermittent fasting vs meal spacing; phone-during-deep-work for some workflows). User gets veto power.
- `preferences` are nudges. Violating one is not even a soft warning — it's just a missed nudge. Splitting them out keeps the Constraint Agent's violation list signal-rich.

**Rule id stability**: `id`s are stable strings. Override rows reference by id, so renaming a rule's `text` is safe; deleting an id requires a migration (zero out matching overrides).

---

## 13. Tips & Communication Policy

Tips are educational nudges drawn from the per-domain `tips` list. They are **separate from motivation** and have a separate budget.

### 13.1 Tip-of-the-day

- Exactly **1 tip per day**, surfaced on the Today screen as `tip_of_the_day`.
- **Selection algorithm** (Execution Agent, see `agent_prompts.md §5`):
  1. Gather candidate tips from the user's active domains.
  2. Filter by trigger: tips with `trigger != null` are only eligible if today's state matches (e.g. `low_energy` tip needs yesterday's check-in `energy <= 2`).
  3. Drop tips shown in the last **30 days** (tracked in `tip_log`). Earlier spec said 14 days; with ~50 tips total the 14-day window cycles within ~3 weeks and feels repetitive. 30 days gives roughly one full rotation per cycle.
  4. From the remaining pool, pick uniformly at random.
  5. If pool is empty, fall back to any non-trigger tip not shown in the last 14 days. Last-resort fallback: re-show the oldest tip.
- Logged to `tip_log` for the dedup window.

### 13.2 Communication Policy (motivation)

Motivation pushes are distinct from tips. They are **affective** ("you're on a 5-day streak"), not educational.

| Aspect | Rule |
|---|---|
| Cap | 1 motivational push/day, max 3/week |
| Trigger | **Event-driven only.** Streak hit, slip recovered, weekly win, comeback. **Never random.** |
| Quiet hours | None inside the user's sleep window. |
| User control | `notification_frequency: low | medium | high` in settings. `low` halves the cap; `high` raises max to 5/week. |
| Throttle source | `notifications_log` table — checked before send. |
| Tone | Behavioural ("you usually skip at this hour"), not promissory ("you will feel great"). |

### 13.3 What surfaces where

| Surface | Content | Source |
|---|---|---|
| Today screen | `tip_of_the_day` (1) + Today's plan | `tips[]` from active domains |
| Push (block boundary) | Nudge copy from Execution Agent template bank | `agent_prompts.md §5` |
| Push (motivational) | Streak/recovery/win events only | event-driven; throttled by `notifications_log` |
| Weekly Review | 1 retrospective tip + strategy options | `tips[]` filtered by week's lagging domain |
| Insights tab | Behavioural patterns (different concept — see `data_model.md §1.10`) | Reflection Agent |

Tips and motivation never share a slot. A push is either a nudge (block-boundary), a tip (rare; on user opt-in), or a motivational event — never two stacked.

---

*Source: derived from `docs/architecture/ux_plan.md` (Onboarding Screen 1) + `aro_pipeline.md` (Agent responsibilities). Last updated: 2026-04-28.*
