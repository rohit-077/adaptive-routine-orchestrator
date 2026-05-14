# Adaptive Routine Orchestrator (ARO) — Scoring System

> Canonical spec for how plans, blocks, and routines are scored.
> Pairs with `domain_templates.md` (rule semantics), `agent_prompts.md` (which agents read this), `data_model.md` (where state is persisted).
> All scoring is **deterministic** given the inputs. LLMs do not invent penalties — they emit violations; the scoring layer turns violations into numbers.

---

## 0. Why scoring (and not just hard/soft)

The 3-tier rule model (`hard / soft / preferences`) tells the **Constraint Agent** what to flag. It does not, by itself, tell the **Negotiator** how to rank alternatives. Two soft violations might be acceptable to trade for one hard breach being avoided; but only if we can compare them on the same number line.

Scoring is the number line. Every violation produces a **penalty**; every satisfied preference produces a **reward**. The Negotiator picks the alternative with the lowest net penalty (penalty − reward). The Planner uses the same formula to rank candidate plans before the Negotiator ever runs.

This also gives the user a coherent dial: **per-category difficulty**. A user who picks `easy` for fitness pays a 0.7× multiplier on every fitness penalty; the orchestrator forgives more. A user who picks `hard` for sleep pays 1.5× — the system gets stricter without renaming any rule.

---

## 1. The Formula

```
PENALTY = base_penalty × severity × category_multiplier × difficulty_multiplier × dynamic_state_multiplier
REWARD  = weight       × satisfaction × category_multiplier × difficulty_multiplier
NET     = sum(PENALTY_violations) − sum(REWARD_satisfied_preferences)
```

Lower NET = better plan. Negotiator ranks alternatives by NET ascending after first sorting on `hard_violations == 0`.

### 1.1 Inputs

| Input | Type | Source |
|---|---|---|
| `base_penalty` | float | per-rule, see §6 table |
| `severity` | float [0, ∞) | per-rule severity function evaluated against the plan + state |
| `category_multiplier` | float | per-domain, see §3 |
| `difficulty_multiplier` | float | user setting × `difficulty_scaling` flag, see §2 |
| `dynamic_state_multiplier` | float | computed daily from check-ins + completion history, see §5 |
| `weight` | float | per-rule (preferences only), see §6 table |
| `satisfaction` | float [0, 1] | per-rule satisfaction function |

### 1.2 Severity in plain English

`severity` is **how badly** the rule is broken, not whether.

- `0` → not violated.
- `(0, 1)` → partial / proportional violation. e.g. sleeping 6h when target is 7h → severity = (7−6)/7 ≈ 0.14.
- `1` → full violation. The rule's worst-case threshold reached.
- `> 1` → **extreme violation**, allowed only for `hard` rules.

**Hard severity is capped at `HARD_SEVERITY_CAP = 3.0`.** The proportional formula stays uncapped (a 0h sleep night is still much worse than a 6h one), but the value is clamped before scoring. Without this cap a single bad event compounds to ~5–10× a normal day's penalty budget and drowns the week. Cap chosen so 3h sleep against a 7h target (raw severity ≈ 0.57) still scores meaningfully below an extreme outlier (raw 1.0) — clamp only triggers above ≈4× the worst realistic case.

Soft rules cap at severity 1. Preferences don't have severity — they have `satisfaction` (the inverse: how well met).

---

## 2. Difficulty System

Every category gets one of three levels at onboarding. User can change later in Settings (logged; surfaced in Weekly Review).

```yaml
user.difficulty:
  fitness:  easy | medium | hard
  diet:     easy | medium | hard
  learning: easy | medium | hard
  sleep:    easy | medium | hard
  career:   easy | medium | hard
  mental:   easy | medium | hard
```

### 2.1 Multipliers

```yaml
difficulty_multiplier:
  easy:   0.7    # forgiving — penalties softened
  medium: 1.0    # default
  hard:   1.5    # strict — penalties amplified
```

### 2.2 `difficulty_scaling` flag (per-rule)

Some rules should **not** scale with difficulty — most notably the absolute sleep floor. If a user picks `easy` for sleep, we still don't want to soften "sleep below 4h is dangerous". The per-rule `difficulty_scaling` boolean (see §6) controls whether the multiplier applies.

```
effective_difficulty_multiplier = difficulty_scaling ? user_difficulty[category] : 1.0
```

Default: `true` for soft + preferences, `true` for most hard rules, `false` for sleep_min_duration and sleep_protected (the absolute floor).

---

## 3. Category Priority Multipliers

Independent of user difficulty. Encodes the orchestrator's opinion that some domains cascade harder than others.

```yaml
category_multiplier:
  sleep:    1.5
  fitness:  1.3
  diet:     1.2
  mental:   1.2
  learning: 1.1
  career:   1.0
```

Sleep failures ripple into every other domain → highest multiplier. Career misses are mostly self-contained → 1.0.

These are **constants**, not user-tunable. They reflect physical/cognitive reality, not preference.

---

## 4. Severity Functions (per rule)

Each rule defines a `severity_function`. The Constraint Agent does not invent these — they're registered in code by `rule_id`. The function takes `(plan, block, user_state)` and returns a non-negative float.

### 4.1 Common templates

| Template | Formula | Used by |
|---|---|---|
| `proportional_below_min(actual, target)` | `max(0, (target - actual) / target)` | sleep_min_duration, learn_daily_minimum, fit_min_weekly_sessions, diet_protein_target, diet_hydration_min |
| `proportional_above_max(actual, target)` | `max(0, (actual - target) / target)` | learn_deepwork_cap, fit_session_duration_cap, sleep_nap_limit (duration) |
| `binary(condition)` | `1.0 if condition else 0.0` | learn_goal_alignment, career_honor_commitments, diet_no_late_caffeine, sleep_no_screens |
| `time_window_breach(start, end, allowed_window)` | overlap_minutes / window_size | fit_no_late_workout, career_no_meetings_before_10 |
| `count_above_max(items, cap)` | `max(0, (count - cap) / cap)` | career_meeting_limit, career_admin_batching, diet_limit_ultraprocessed |
| `variance_breach(actual, target, allowed_variance)` | `max(0, (|actual - target| - allowed_variance) / allowed_variance)` | sleep_consistency |
| `signal_check(state_expr)` | `1.0` if state matches, else `0.0` | fit_injury_guard, mental_overload_guard |

### 4.2 Worked examples

```python
# sleep_min_duration (hard, target=7h)
def severity(plan, _, state):
    actual = plan.sleep_hours
    target = 7
    # NOT clamped — extreme values produce severity > 1 (allowed for hard rules)
    return max(0, (target - actual) / target)
# 6h → 0.143    5h → 0.286    3h → 0.571    0h → 1.0

# fit_no_late_workout (soft, forbid_within_2h_before_sleep_window)
def severity(plan, block, state):
    if block.kind != "exercise": return 0
    forbid_start = state.sleep_window_start - timedelta(hours=2)
    overlap = max(0, min(block.end, state.sleep_window_start) - max(block.start, forbid_start))
    raw = overlap.minutes / 120
    return min(1.0, raw)   # soft → capped at 1

# learn_morning_priority (soft, prefer_before 12:00)
def severity(plan, block, state):
    if block.kind != "deep_work": return 0
    if block.start.hour < 12: return 0
    hours_late = (block.start.hour - 12) + block.start.minute / 60
    return min(1.0, hours_late / 8)   # max severity at 20:00 deep-work
```

---

## 5. Dynamic State Multiplier

Daily-recomputed boost/dampen on each domain's penalty, based on the user's recent state. This is what makes the orchestrator **adaptive** vs static.

### 5.0 Direction (compassion, not punishment)

The multiplier's job is to **distinguish struggling from slacking**:

- **Struggling** (low energy, low sleep, high stress + skips that align with poor conditions) → multiplier < 1.0 ("compassion"). The system already knows the user is depleted; piling penalties makes the next day harder, not better.
- **Slacking** (good conditions, no signal of overload + skips anyway) → multiplier > 1.0 ("pressure"). The system holds the line.
- **Risk-reduction** (sleep debt, soreness) → category-specific dampening (e.g. fitness × 0.7 when sleep-debt) so the planner stops *piling new load on someone already breaking*. This is risk management, not punishment.

This reverses the naïve "more violations → bigger multiplier → bigger penalty" loop, which would amplify a death spiral.

### 5.1 Inputs (read at start of every plan cycle)

- Last 7 days of completions (per-domain adherence)
- Last 7 days of check-ins (energy, mood, soreness, stress)
- Last 14 days of sleep duration
- Last 7 days of reflection answers + free-text notes (qualitative signals — only used by the Reflection Agent path, §5.3)

### 5.2 Hybrid computation: rules-base + LLM adjustment

```
rules_base   = f(sleep_debt, completion_rate, soreness, stress)   # deterministic, §5.2.1
llm_adjust   = reflection_agent_state_synthesis(...)              # ∈ [-0.5, +0.5], §5.3
final[dom]   = clamp(rules_base[dom] + llm_adjust[dom], 0.5, 2.0)
```

The clamp is `[0.5, 2.0]` (tightened from earlier `[0.5, 2.5]`): combined with category × difficulty multipliers the realistic stack ceiling is now ≈ `1.5 × 1.5 × 2.0 = 4.5×`, down from `5.6×`. Caps the worst-case explosion identified in pre-code audit.

#### 5.2.1 Rules base (deterministic floor)

| Trigger | Effect on `rules_base` |
|---|---|
| 7-day rolling sleep < 7h on ≥ 3 nights | `sleep += 0.4`, `fitness -= 0.3` (don't pile workouts on debt) |
| Check-in mood ≤ 2 OR stress ≥ 3 (yesterday) | `mental += 0.2`, `career -= 0.1` (compassion on cognitive load) |
| Check-in soreness ≥ 3 (yesterday) | `fitness -= 0.3` (compassion; injury-guard does the hard reject) |
| Adherence < 50% in any domain over 7d AND check-ins show low energy | that domain `-= 0.2` (struggling — soften) |
| Adherence < 50% in any domain over 7d AND check-ins show normal energy | that domain `+= 0.2` (slacking — pressure) |
| Adherence > 85% in any domain over 7d | that domain `-= 0.15` (forgive minor breaches; user is on track) |
| Streak ≥ 7 in a domain | that domain `-= 0.1` (light forgiveness; momentum is its own value) |

Adjustments are **additive** to a base of `1.0`. Multiple triggers compose by addition. The struggling/slacking branch is the key compassion-direction fix — same low adherence reads opposite given the qualitative signal.

### 5.3 Reflection Agent state synthesis (LLM adjustment layer)

Once daily, **before** the plan generation cycle, the Reflection Agent runs in a third mode (Mode C — see `agent_prompts.md §3`) to add qualitative nuance the rules base can't see (free-text notes, branching reflection answers, narrative patterns).

**Output per domain** (Pydantic, validated):
```python
class DomainStateAdjustment(BaseModel):
    domain: Domain
    adjustment: float        # ∈ [-0.5, +0.5]; clamped server-side
    posture: Literal["compassion", "neutral", "pressure"]
    rationale: str           # 1-2 sentences — surfaced in Debates tab
    signals: list[str]       # ["sleep_debt_4h", "stress_high_3d", ...]
```

**Why hybrid, not pure LLM**: a pure LLM dynamic state is non-deterministic, hard to debug, and a single hallucination ships into every penalty calc. A pure rules base can't read "I have a deadline at work, fitness is on hold this week" from free text. Hybrid keeps the floor explainable + bounded, lets the LLM add ±0.5 of nuance, and **always logs the rationale** — visible in the Debates tab so the user can ask "why was today softer?".

**Failure mode**: if the Reflection Agent times out or fails validation, `llm_adjust` defaults to `{dom: 0.0 for dom in domains}`. The rules base alone is a complete, valid multiplier set — the LLM is enhancement, never load-bearing.

### 5.4 Persistence

Computed once per day per user and stored in `daily_dynamic_state` (see `data_model.md §1.15`). The Constraint Agent and Negotiator read this row; they don't recompute. The row stores both the rules-base contribution and the LLM adjustment separately for full audit.

---

## 6. Per-Rule Scoring Table

Source of truth for `base_penalty`, `weight`, `severity_function`, `difficulty_scaling`. Loaded from `api/scoring/rules.yaml` at boot, joined to the rule definitions in `domain_templates.md` by `rule_id`.

### 6.1 Hard rules (base 20–40, severity capped at `HARD_SEVERITY_CAP=3.0`)

| `rule_id` | `base_penalty` | `severity_function` | `difficulty_scaling` |
|---|---|---|---|
| `fit_recovery_after_intense` | 22 | `binary(back_to_back_high_intensity)` | true |
| `fit_injury_guard` | 25 | `signal_check(checkin.energy<=2 OR checkin.soreness>=3)` | true |
| `fit_min_weekly_sessions` | 20 | `proportional_below_min(weekly_sessions, 3)` | true |
| `diet_protein_target` | 22 | `proportional_below_min(protein_g, target_protein_g)` | true |
| `diet_hydration_min` | 20 | `proportional_below_min(water_ml, target_water_ml)` | true |
| `diet_calorie_alignment` | 25 | `proportional_deviation(kcal, target_kcal, band=0.10)` | true |
| `learn_daily_minimum` | 22 | `proportional_below_min(focus_minutes, 60)` | true |
| `learn_break_between` | 20 | `binary(any_back_to_back_no_break)` | true |
| `learn_goal_alignment` | 24 | `binary(any_block_without_goal_id)` | false |
| `sleep_min_duration` | 30 | `proportional_below_min(sleep_hours, 7)` | **false** |
| `sleep_consistency` | 22 | `variance_breach(sleep_start, target, 45min)` | true |
| `sleep_protected` | 35 | `binary(any_alternative_reduces_sleep_below_min)` | **false** |
| `career_deepwork_block` | 25 | `binary(no_deepwork_block_60min)` | true |
| `career_honor_commitments` | 35 | `binary(any_overlap_with_fixed_event)` | false |
| `career_top_task_progress` | 20 | `binary(no_block_tagged_top_task)` | true |
| `mental_daily_offload` | 22 | `proportional_below_min(offload_minutes, 20)` | true |
| `mental_overload_guard` | 25 | `signal_check(checkin.mood<=2 OR checkin.stress>=3)` | true |

### 6.2 Soft rules (base 5–15, severity capped at 1)

| `rule_id` | `base_penalty` | `severity_function` | `difficulty_scaling` |
|---|---|---|---|
| `fit_no_late_workout` | 8 | `time_window_breach(block, sleep_window_start - 2h)` | true |
| `fit_post_meal_gap` | 6 | `proportional_below_min(minutes_since_heavy_meal, 60)` | true |
| `fit_session_duration_cap` | 7 | `proportional_above_max(duration_min, 90)` | true |
| `diet_limit_ultraprocessed` | 10 | `count_above_max(weekly_ultraprocessed_meals, 2)` | true |
| `diet_meal_spacing` | 6 | `proportional_outside_band(hours_between, 3, 5)` | true |
| `sleep_no_screens` | 8 | `binary(screen_within_45min_of_sleep)` | true |
| `sleep_winddown_block` | 8 | `binary(no_winddown_block)` | true |
| `sleep_no_late_caffeine` | 10 | `binary(caffeine_after_14_00)` | true |
| `learn_deepwork_cap` | 7 | `proportional_above_max(duration_min, 120)` | true |
| `learn_morning_priority` | 6 | `proportional_above_max(start_hour, 12)` | true |
| `learn_distraction_control` | 8 | `binary(phone_present_during_deepwork)` | true |
| `career_meeting_limit` | 8 | `count_above_max(meetings_today, 4)` | true |
| `career_context_switch_limit` | 7 | `count_above_max(distinct_kinds_today, 4)` | true |
| `career_admin_batching` | 6 | `count_above_max(admin_blocks_today, 1)` | true |
| `mental_breaks_between_blocks` | 6 | `binary(any_back_to_back_intensive)` | true |
| `mental_social_contact` | 8 | `binary(no_social_contact_24h)` | true |

### 6.3 Preferences (rewards, no severity)

`weight` becomes the reward magnitude. `satisfaction` ∈ [0,1] from a per-rule satisfaction function (mostly binary; some proportional).

| `rule_id` | `weight` | `satisfaction_function` | `difficulty_scaling` |
|---|---|---|---|
| `fit_morning_pref` | 5 | `binary(workout.start.hour < 12)` | true |
| `fit_steps_baseline` | 4 | `proportional_in_band(steps, 6000, 10000)` | true |
| `fit_progressive_overload` | 4 | `binary(load_increased_week_over_week)` | true |
| `diet_home_cooked_bias` | 4 | `proportional(home_cooked_meals / total_meals)` | true |
| `diet_fiber_target` | 3 | `proportional_in_band(fiber_g, 25, 35)` | true |
| `diet_consistent_meal_times` | 4 | `binary(meal_times_within_30min_of_typical)` | true |
| `learn_active_recall` | 4 | `binary(recall_logged_in_block)` | true |
| `learn_spaced_repetition` | 4 | `binary(reviewed_within_48h)` | true |
| `learn_single_focus` | 3 | `binary(one_topic_per_block)` | true |
| `sleep_morning_light` | 4 | `binary(sunlight_within_60min_of_wake)` | true |
| `sleep_cool_dark_room` | 3 | `binary(env_optimized_per_user_setting)` | true |
| `sleep_nap_limit` | 3 | `binary(nap_under_30min_before_15)` | true |
| `career_skill_growth` | 4 | `binary(weekly_skill_block_present)` | true |
| `career_networking` | 4 | `binary(weekly_networking_touchpoint)` | true |
| `career_morning_focus` | 4 | `binary(deepwork_before_first_meeting)` | true |
| `mental_mindfulness` | 4 | `binary(mindfulness_block_today)` | true |
| `mental_low_stimulation_time` | 3 | `binary(scroll_minutes_under_30)` | true |
| `mental_reflection` | 4 | `binary(reflection_logged_today)` | true |

> Calibration note: penalty bands were chosen so a single hard breach (~25 × 0.5 severity × 1.5 cat × 1.0 diff × 1.0 dyn ≈ 19) outweighs the sum of typical soft breaches in the same domain (~3 soft × 8 × 0.6 severity ≈ 14). Tune in evals; do not rebalance ad-hoc in production.

---

## 7. Weekly Correction Layer

Penalties accumulate across the week and create an additional pressure: repeated misses cost more than isolated ones.

```
weekly_extra_penalty[domain] = streak_violations[domain] × decay_curve(streak_violations[domain])
where decay_curve(n) = 0 for n <= 1, n^1.3 otherwise
```

Applied to the **next plan generation** for that domain. So:

- 1 bad sleep day → no extra weekly pressure on tomorrow's plan.
- 3 bad sleep days → `3^1.3 ≈ 4.2` extra pressure unit added to all sleep penalty calcs.
- 5 bad sleep days → `5^1.3 ≈ 8.1` — Negotiator now refuses any alternative that risks a 6th.

Rolled up nightly into `weekly_penalty_rollup` (see `data_model.md §1.16`). Surfaced **daily** on `/plans/today` as `weekly_pressure[domain] = {streak, extra_penalty}` so the user sees it accruing — not as a Sunday-only surprise. Also surfaced on `/weekly/review` for the historical roll-up.

---

## 8. Reward Formula (Preferences)

Same shape as penalty, simpler:

```
REWARD = weight × satisfaction × category_multiplier × difficulty_multiplier
```

A morning workout for a user on `medium` fitness:
```
weight=5  ×  satisfaction=1  ×  cat=1.3  ×  diff=1.0  =  6.5
```

Rewards are summed across satisfied preferences and **subtracted** from the plan's net penalty. Negotiator picks lowest net.

Hard rule satisfaction is **not** rewarded — meeting the floor is the floor, not a win.

---

## 9. End-to-End Example

User picked: Sleep + Fitness + Career.
Difficulty: `sleep=hard`, `fitness=medium`, `career=hard`.
Last 3 nights: 5h, 6h, 5h sleep. Yesterday's check-in: energy=2.

**Dynamic state today:**
- Rolling sleep < 7h on 3 nights → `sleep × 2.0`, `fitness × 0.7`
- Energy ≤ 2 → no extra (only triggers on mood/stress)

So today: `dynamic.sleep = 2.0`, `dynamic.fitness = 0.7`, `dynamic.career = 1.0`.

**Candidate Plan A**: workout 19:30 (1h before sleep window 21:30). Sleep target 7h.
- `fit_no_late_workout` violated. severity=1 (block fully inside forbid window).
  - penalty = 8 × 1.0 × 1.3 × 1.0 × 0.7 = **7.28**
- All hard rules satisfied; `fit_morning_pref` not satisfied (no reward).
- Net: 7.28

**Candidate Plan B**: skip workout entirely; sleep 7h.
- `fit_min_weekly_sessions` partial: 2 sessions this week vs target 3 → severity = 1/3 = 0.33
  - penalty = 20 × 0.33 × 1.3 × 1.0 × 0.7 = **6.01**
- Net: 6.01

**Candidate Plan C**: workout 06:30 morning, sleep 7h.
- All rules satisfied.
- `fit_morning_pref` reward: 5 × 1 × 1.3 × 1.0 = **6.5**
- Net: −6.5

Negotiator picks C. If 06:30 conflicts with the user's wake_time, B beats A.

This is the entire point: a 5h sleep night blocked by `sleep_protected` (severity could exceed 1, hits 30 × 0.286 × 1.5 × 1.0 (no diff scaling on sleep_min) × 2.0 ≈ 25.7) makes any "skip sleep to fit a workout" alternative non-viable automatically.

---

## 10. Implementation Notes

- **Severity functions live in code**, not YAML. `api/scoring/severity.py` registers each by `rule_id`. Tests in `api/evals/scoring/`.
- **Boot validation (registry coherence)**: at startup, `api/scoring/__init__.py` asserts that (a) every `rule_id` listed in `domain_templates.md` has a matching entry in `rules.yaml`, (b) every entry in `rules.yaml` has a registered severity (or satisfaction) function in `severity.py`, (c) every `difficulty_scaling=false` rule is on the explicit allowlist (sleep_min_duration, sleep_protected, learn_goal_alignment, career_honor_commitments). Mismatch = `RuntimeError` at boot, not a silent runtime fail.
- **Constants in `api/scoring/config.yaml`**: difficulty_multipliers, category_multipliers, dynamic_state rules, weekly decay curve, `HARD_SEVERITY_CAP=3.0`. Single file → single review for any tuning change.
- **Per-rule `base_penalty` / `weight` in `api/scoring/rules.yaml`**: matches the §6 tables 1:1. Loaded at boot; mismatches with `domain_templates.md` rule ids = boot failure.
- **Caching**: `daily_dynamic_state` is computed by a scheduler at 04:00 user-local. Plan generation reads it; never recomputes inline.
- **Audit trail**: every committed plan stores its computed `(net_penalty, breakdown, difficulty_snapshot, plan_version)` JSON in `plans.scoring` (see `data_model.md`) so /weekly/review can replay numbers without recomputing AND historical scores stay stable when the user changes difficulty mid-week.
- **Difficulty snapshot is locked at plan-generation time**: the `users.difficulty` map is read once when the plan is built, frozen into `plans.scoring.difficulty_snapshot`, and used for every score computed against that plan. A user flipping fitness easy → hard mid-day does NOT retroactively rescore today's plan; the change applies to the next plan cycle.
- **Plan version hash**: each plan carries `plan_version = sha256(rules_catalogue_version | difficulty_snapshot | overrides_snapshot)`. Stable bytes for the same inputs. Lets the audit trail prove "this plan was scored under this exact configuration".
- **Tuning workflow**: change a number → bump `scoring.config_version` → re-run eval suite → ship. Never ship without evals.

---

## 11. Pause Mode (vacation, illness, intentional break)

Users can pause scoring for a date range. While paused:
- **No penalties accrue** for any domain. `daily_dynamic_state` is still computed (so we can resume cleanly) but never multiplied into a penalty.
- **No motivation pushes** (`agent_prompts.md §9.2` already drops pushes during pause).
- **Streak counters freeze** rather than reset. A pause is not a failure.
- **Plan generation continues** if the user wants — but everything is annotated `paused: true` and excluded from adherence stats.

Storage: `users.paused_until DATE` (NULL = active). UI: Settings → "Pause until…". Auto-resume after the date.

Without this, a user who gets the flu for 5 days returns to a dynamic-state nuke (compassion direction softens it, but a frozen state is cleaner and honest).

---

## 12. Adherence Tracking (Raw + Normalized)

Two numbers, both stored:

- **Raw NET penalty**: the absolute number from §1's formula. Comparable for one user across time.
- **Normalized adherence %**: `1 - (net_penalty / max_possible_penalty_for_this_plan)`, scaled 0–100. Comparable **across users** with different difficulty settings.

Why both: a user on `easy` for everything who skips half their plan and a user on `hard` for everything who skips half their plan have very different raw penalties but similar adherence %. Future analytics, leaderboards, and weekly trends should use the normalized metric. Penalty magnitude (and the Negotiator's ranking) uses the raw.

Stored on every `plans.scoring`:
```
plans.scoring = {
  net_penalty: 124.6,
  max_possible_penalty: 380.0,        # if every rule were maximally violated under current diff/dyn
  adherence_pct: 0.672,                # 1 - net/max, clamped [0,1]
  ...
}
```

`max_possible_penalty` is computed alongside the actual one — same loop, severity=1 instead of actual. Cheap.

---

## 13. What this enables

1. **User control without rule explosion**: one slider per domain (easy/medium/hard) gives the user real influence over how strict the orchestrator feels.
2. **Adaptive without retraining**: dynamic state multipliers respond to last-7-day reality. No model retraining needed. The Reflection Agent layer adds qualitative nuance on top of the deterministic floor.
3. **Honest trade-offs**: the Negotiator can say "this alternative costs 4.2 net, the other 6.1, picking the cheaper" — auditable and explainable.
4. **Sleep wins by math, not by special case**: sleep's category multiplier (1.5) + non-scaling difficulty + dynamic state response means it dominates the formula without ad-hoc "Sleep wins" overrides. The Negotiator's tie-break for Sleep is now redundant (kept for safety; same answer).
5. **Forgives imperfection by design**: severity is proportional, hard cap prevents explosions, compassion direction softens penalties when the user is genuinely struggling, pause mode handles legitimate breaks. The system pushes when it should and steps back when it should.
6. **Cross-user comparability**: normalized adherence % lets analytics work across users with different difficulty settings. Raw penalty stays the operational currency for the Negotiator.
7. **Stable history**: difficulty snapshot + plan version mean a score computed Tuesday is the same number on Sunday's review, even if the user changed difficulty Wednesday. No silent rescoring.

---

*Source: derived from user spec (2026-04-28), patched per pre-code audit (2026-04-29). Pairs with `domain_templates.md` (rule semantics), `agent_prompts.md` (consumers, esp. §3 Mode C), `data_model.md` (state). Last updated: 2026-04-29.*
