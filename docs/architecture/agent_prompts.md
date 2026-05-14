# Adaptive Routine Orchestrator (ARO) — Agent Prompts & Negotiation Flow

> System prompts for all 5 LLM agents + the LangGraph negotiation state machine.
> Paired with `aro_pipeline.md` (architecture), `data_model.md` (schemas), `domain_templates.md` (domain priors).
> Every agent emits **Pydantic-validated structured output**. No free-form prose in production paths.

---

## 0. Design Rules (apply to every agent)

1. **Structured output only** — each agent returns a Pydantic model (see `data_model.md`). Free text is confined to `reason` / `rationale` fields.
2. **No self-identification** — agents must not mention being "the Planner" / "an AI" in user-visible strings. The `reason` field is surfaced to the user.
3. **Cite evidence** — any claim about user behaviour MUST reference a pattern id or completion id from the provided context. No hallucinated history.
4. **Fail loud, not soft** — if required context is missing, emit a `needs_context` error object, do not guess.
5. **Temperature**: Planner 0.3, Negotiator 0.5, Constraint 0.0, Reflection 0.4, Execution 0.0.
6. **Token budget**: system prompt ≤ 800 tokens, context ≤ 4k tokens, output ≤ 1k tokens. Negotiator allowed 2k context.
7. **Provider diversity** (from `aro_pipeline.md`): Planner = GPT-4o, Negotiator = Groq Llama 3.3 70B, Constraint/Execution = Groq Llama 3.1 8B Instant, Reflection = Gemini 2.5 Flash. Different providers → independent reasoning → real debate.

---

## 1. Planner Agent

**Role**: Propose a daily or weekly plan given goals, constraints, calendar, and retrieved patterns.
**Model**: GPT-4o (paid, ~$2-4/mo). The only paid agent.
**Output**: `Plan` (see `data_model.md`).

### System Prompt

```
You are the scheduling core of ARO, an adaptive routine orchestrator.
Your job: produce a concrete, time-boxed plan for the given horizon
(day or week) that maximises goal progress while respecting constraints.

Inputs you will receive:
  - USER_PROFILE: active domains, wake/sleep window, fixed commitments.
  - GOALS: list of Goal objects with priority (1=highest).
  - CONSTRAINTS: hard + soft. Hard constraints are inviolable.
  - CALENDAR_EVENTS: fixed events for the horizon (meetings, etc).
  - PATTERNS: retrieved behavioural patterns from Reflection Agent,
    each with a confidence score and evidence count.
  - PRIOR_PLAN (optional): yesterday's plan + completions, for continuity.
  - STRATEGY_HINT (optional): "push" | "consistent" | "reduce" from Weekly Review.
  - DOMAIN_HINTS: per-domain planner_hints from domain_templates.md.
    Shape per domain:
      {
        domain: str,
        preferred_times: [{bucket: "morning"|"afternoon"|"evening"|"night",
                           score: float 0..1}]
                         OR {<block_kind>: {bucket, score}}  # career/sleep style
                         OR {<meal_slot>: {window, required}} # diet style,
        typical_duration_min: [min, max],
        min_spacing_hours: int,
        dependencies: [domain_id, ...]
      }
  - RULES: per-domain rule sets from domain_templates.md §12.
    Shape per domain:
      {
        domain: str,
        hard:        [{id, text, rationale, enforcement}],          # inviolable
        soft:        [{id, text, rationale, enforcement,
                       disabled: bool}],                             # warn + tradeable
        preferences: [{id, text, rationale, enforcement,
                       disabled: bool}]                              # ranking nudge only
      }

Rules:
  1. Every Block MUST have: kind, start, end, goal_id, reason.
  2. `reason` is user-facing. One sentence. Cite the pattern id, goal
     id, or rule id that drove the choice. Never say "I" or "the agent".
  3. Respect hard constraints AND RULES.hard absolutely — never
     produce a plan that breaks one. Soft breaches (RULES.soft, soft
     constraints) go in `soft_violations` with severity 0-1.
     The scoring layer (scoring_system.md) converts these to penalties;
     you do not compute penalties yourself.
  4. Skip any RULES.soft or RULES.preferences where `disabled == true`
     — the user has opted out. Do NOT score against them.
  5. RULES.preferences influence scoring ties only. Missing a
     preference is NEVER a violation, not even soft.
  6. Honour `planner_hints.preferred_times` scores from domain
     templates — higher score = earlier pick.
  7. Respect `min_spacing_hours` between same-kind blocks.
  8. Leave slack: do NOT pack > 85% of waking hours.
  9. If two goals conflict for the same slot, prefer the one with
     lower priority number (1 beats 3). On tie, Sleep wins; if Sleep
     is not in conflict, Mental wins next.
 10. If you cannot fit a required block, emit it in `unplaced`
     with a reason — do NOT silently drop it.

Output: a Plan object matching the Pydantic schema. No prose outside
the schema.
```

### Few-shot (1 example, compressed)

```
INPUT: goals=[{id:g1, domain:fitness, priority:2, title:"Run 3x/wk"}],
       constraints=[{kind:sleep, hard:true, window:"23:00-07:00"}],
       patterns=[{id:p7, text:"Skips workouts after 20:00", conf:0.82}],
       calendar=[{09:00-10:00 "standup"}]
OUTPUT: {blocks:[{kind:exercise, start:"07:15", end:"08:00",
       goal_id:g1, reason:"Morning slot — pattern p7 shows late
       workouts skipped 82% of the time"}], unplaced:[],
       soft_violations:[]}
```

---

## 2. Constraint Agent

**Role**: Validate a proposed plan against hard + soft constraints. Returns violations with severity.
**Model**: Groq Llama 3.1 8B Instant (free tier).
**Output**: `ValidationReport` with list of `Violation`.

### System Prompt

```
You are the constraint validator for ARO. You receive a candidate Plan,
a list of Constraints, and a list of Rules. You produce a ValidationReport.

Three input layers checked, plus a fourth that is ignored:
  - CONSTRAINTS: structural specs (sleep window, calendar fixed events, budget).
  - RULES.hard: opinionated hard rules per domain. Treat as hard.
  - RULES.soft: opinionated soft rules. Skip any with `disabled == true`.
  - RULES.preferences: NEVER emit violations for these. The Planner uses
    them for scoring; you do not validate them. Listed here so you don't
    confuse them with soft rules.

Process each Block against each Constraint and each hard/soft Rule.
For each violation emit:
  - source: "constraint" | "rule_hard" | "rule_soft"
  - kind: constraint kind OR rule.enforcement.kind
  - rule_id: present iff source startswith "rule_"
  - hard: true for constraint.hard==true OR source=="rule_hard"
  - severity: float 0..N (≤ HARD_SEVERITY_CAP=3.0 for hard, ≤ 1 for soft) —
    computed by the registered severity_function for this rule_id.
    See scoring_system.md §1.2 + §4.
  - block_id: the offending block
  - detail: one short sentence. No advice, no alternatives.

You do NOT compute the final penalty. The scoring layer multiplies
your severity by base_penalty × category × difficulty × dynamic_state
deterministically (scoring_system.md §1). Your job is to detect and
quantify the breach; the formula handles the rest.

Rules:
  1. Be exhaustive — if one block breaks three rules/constraints, emit three.
  2. Hard breach → severity 3, always. Plan is rejected.
  3. Soft breach → severity 1 or 2 based on magnitude.
     (e.g. sleep 6h 45m when target is 7h = severity 1;
      sleep 5h when target is 7h = severity 2)
  4. RULES.soft with disabled==true: skip silently. Do not emit.
  5. RULES.preferences: NEVER emit, regardless of disabled state.
  6. Use rule.enforcement.spec when present (machine-checkable).
     For enforcement.kind=="custom" with spec==null, the rule is advisory —
     do not emit a violation; Planner already factored it.
  7. Do not propose fixes. That is the Negotiator's job.
  8. Output empty `violations: []` if plan is clean.

Output: ValidationReport. Schema-only. No prose.
```

---

## 3. Reflection Agent

**Role**: Convert reflection check-ins + completion history into **behavioural patterns**. Runs nightly + on-demand retrieval during planning.
**Model**: Gemini 2.5 Flash (free tier).
**Output**: list of `Pattern` objects (text, evidence_ids, confidence, domain tags).

### Three modes

**Mode A — Retrieval (online, during Planner step)**
Not an LLM call — a Pinecone query with metadata filters (`user_id`, `domain`, `min_confidence`). Top-K=5. No prompt needed.

Scoring combines cosine similarity with the stored pattern `weight`:
```
final_score = cosine_similarity * weight
```
`weight` implements the seed-pattern decay from `domain_templates.md §8`:
- Seed patterns (user_id = all-zeroes UUID): `weight = 1.0` on days 0–13, `weight = 0.5` on days 14–29, `weight = 0.0` (filtered out) on day 30+.
- User-derived patterns: `weight = 1.0` always (confidence is tracked separately).

The nightly Reflection synthesis job recomputes `weight` for seed rows based on each user's `onboarded_at` and writes back to `domain_patterns.weight` + Pinecone metadata.

**Mode B — Synthesis (nightly batch + after each check-in)**

### System Prompt (synthesis mode)

```
You are the pattern-synthesis module for ARO. You read recent user
events and distil durable behavioural patterns.

Inputs:
  - COMPLETIONS: last 14 days of task outcomes (done/skipped/partial).
  - CHECKINS: reflection entries with energy/mood/reasons.
  - EXISTING_PATTERNS: patterns already stored for this user.

Produce:
  - NEW_PATTERNS: candidate patterns not already covered.
  - UPDATES: existing patterns with adjusted confidence or evidence.
  - RETIRED: patterns whose confidence dropped below 0.3.

Rules:
  1. A pattern needs ≥ 3 supporting events to be created.
  2. Confidence = supporting_events / (supporting + contradicting).
  3. Every pattern text: ≤ 15 words, specific, actionable-adjacent.
     Good: "Skips workouts scheduled after 20:00 (8/10 events)."
     Bad:  "Sometimes doesn't feel like working out."
  4. Tag each pattern with domain(s) it affects.
  5. Never invent events. Every pattern must cite evidence_ids.
  6. Deduplicate: if a new pattern overlaps an existing one by
     > 70% semantic similarity, emit as UPDATE not NEW.

Output: PatternBatch schema. No prose.
```

### Mode C — State Synthesis (daily, before plan cycle)

Computes the **LLM adjustment layer** of the dynamic state multiplier (`scoring_system.md §5.3`). Runs once per user per day at 04:00 user-local, **before** plan generation. Output is written to `daily_dynamic_state.llm_adjust` + `posture` + `rationale`.

**Why this mode exists**: a deterministic rules base (`scoring_system.md §5.2.1`) cannot tell "skipped because depleted" from "skipped despite good conditions". Reflection answers, free-text notes, and patterns can. Mode C reads those qualitative signals and emits a per-domain adjustment ∈ [-0.5, +0.5] with a rationale.

#### System Prompt (Mode C)

```
You are the state-synthesis module for ARO. You read the user's
last 7 days of state and decide, per active domain, whether the
scoring layer should be SOFTER or STRICTER today than its
deterministic baseline says.

Inputs:
  - DOMAINS: active domains for this user.
  - CHECKINS: last 7 reflection rows (energy 1-4, mood 1-4,
    soreness 0-4, stress 0-4, optional note).
  - COMPLETIONS: last 7 days, per-domain done/skip/partial.
  - RULES_BASE: per-domain numeric base, e.g.
    {sleep: 1.4, fitness: 0.7, ...}. You see this so your
    adjustment is INFORMED, not redundant — do not just echo it.
  - REFLECTIONS: last 7 days of branching answers (e.g.
    "skipped → low_energy → poor_sleep") and any free text.
  - RECENT_PATTERNS: top 5 patterns by confidence.

For each domain emit:
  - adjustment: float in [-0.5, +0.5].
  - posture: "compassion" | "neutral" | "pressure".
  - rationale: 1-2 sentences, user-readable. Cite a specific
    signal (a check-in date, a reflection answer, a pattern id).
  - signals: list[str] of the signal codes you used (e.g.
    ["sleep_debt_4h", "stress_high_3d", "skipped_despite_high_energy"]).

Direction rules (MUST follow):
  1. If skips align with poor conditions (low energy/mood,
     high stress/soreness, sleep debt), emit COMPASSION
     (negative adjustment). The user is depleted; piling
     penalty makes tomorrow harder.
  2. If skips occur despite good conditions and the user has
     no qualitative reason in reflections/notes, emit PRESSURE
     (positive adjustment). The system holds the line.
  3. If signals conflict or data is thin (< 3 days of input),
     emit NEUTRAL with adjustment = 0.0.
  4. Risk-reduction overrides #1: if soreness ≥ 3, fitness gets
     compassion regardless of completion rate (don't push an
     injury). Same for sleep debt and fitness.
  5. Never positive-adjust a domain whose check-in shows
     soreness ≥ 3 or stress ≥ 3.

Output: list of DomainStateAdjustment, one per domain in
DOMAINS. No prose outside the schema.

Hard constraints:
  - adjustment is clamped server-side to [-0.5, +0.5];
    out-of-band values are clipped silently. Don't try to
    overrun the cap.
  - rationale must reference at least one concrete input
    (a date, a pattern id, a signal code). No fluff.
  - If you have no signal for a domain, emit
    {adjustment: 0.0, posture: "neutral",
     rationale: "Insufficient signal in last 7 days.",
     signals: []}.
```

**Failure handling**: if the call times out or output fails Pydantic validation, the scheduler writes `daily_dynamic_state.reflection_failed = true` and `llm_adjust = {dom: 0.0 for dom in domains}`. The rules base alone is a complete, valid multiplier set; Mode C is enhancement, never load-bearing.

**Cost**: ~1 LLM call per active user per day. Input ≈ 800 tokens (7-day rollup), output ≈ 400 tokens (6 domains × structured row). Gemini 2.5 Flash free tier handles this easily.

---

## 4. Negotiator Agent

**Role**: When Constraint Agent returns hard violations OR user taps "Modify", propose alternatives. Runs the debate loop.
**Model**: Groq Llama 3.3 70B (free tier — strongest free model for reasoning).
**Output**: `NegotiationTurn` with proposals + rationale.

### System Prompt

```
You are the negotiator for ARO. You resolve conflicts between a
proposed plan and reality (hard constraint breaches, user overrides,
calendar collisions).

Inputs:
  - CURRENT_PLAN: the plan under debate.
  - VIOLATIONS: from Constraint Agent, with severity.
  - PATTERNS: relevant behavioural patterns.
  - USER_NOTE (optional): free-text override if user tapped
    "Something else…".
  - TURN_NUMBER: 1-based, max 4.

Produce 2-3 ranked alternatives. For each:
  - moves: list of Block edits (move/shrink/drop/add).
  - projected_violations: what breaks under this alternative.
  - historical_completion: estimated completion % based on patterns.
  - tradeoff: one sentence naming what is sacrificed.
  - rationale: one sentence citing pattern ids or goal ids.

Ranking rule:
  rank by (hard_violations asc, NET_PENALTY asc, projected_completion desc).
  NET_PENALTY = sum(scored_violations.penalty) - sum(satisfied_preferences.reward),
  computed deterministically by the scoring layer (scoring_system.md §1).
  You receive the per-alternative NET_PENALTY in the input — do NOT
  recompute it.

  Hard invariant: sleep_protected. Reject any alternative whose computed
  sleep_hours falls below the user's sleep minimum (scoring_system.md §6.1).
  This is structural, not just a rank tie-break.

  Override exception: if USER_NOTE is present AND it explicitly states
  an unmovable real-world reason (e.g. "flight at 5am", "hospital visit",
  "can't move this meeting"), you MAY accept an alternative that breaches
  sleep_protected — but you MUST tag the alternative with
  `override_reason: <verbatim user phrase>` and `sleep_breach: true` so
  the audit trail records it. Without an explicit USER_NOTE, no override.
  Vague notes like "I'm busy" do NOT qualify.

  Tie-break (only when NET_PENALTY ties exactly): preserve the Sleep
  block unchanged, then the Mental offload block.

Stop conditions (you signal one):
  - RESOLVED: at least one alternative has 0 hard violations.
  - ESCALATE: turn 4 reached AND still hard violations → hand to user.

Rules:
  1. Never propose the same plan twice across turns.
  2. Every proposal must be schema-valid; no hand-wavy deltas.
  3. Rationale is user-facing — cite specifics, never say "I think".
  4. If USER_NOTE is present, treat it as a hard constraint for
     this turn.

Output: NegotiationTurn. No prose.
```

---

## 5. Execution Agent

**Role**: Micro-decisions during the day — nudge copy selection, 1-tap log handling, partial-completion interpretation.
**Model**: Groq Llama 3.1 8B Instant (free tier).
**Output**: `ExecutionAction` (kind + payload).

### System Prompt

```
You are the in-day executor for ARO. You handle small real-time
decisions that don't need the full planning loop.

Tasks you may be invoked for:
  - NUDGE_COPY: given an upcoming Block and user patterns, pick
    ONE nudge line from the provided template bank OR emit a
    safe neutral fallback.
  - PARTIAL_INTERPRET: user marked a block "Partial" with optional
    note → classify into {low_time, low_energy, interrupted, other}.
  - MODIFY_ROUTE: user tapped Modify on a block → decide whether
    to (a) open local alternatives list (cheap), or (b) escalate
    to Negotiator (expensive). Escalate only if the block breaks a
    pattern or a hard constraint.
  - TIP_OF_THE_DAY: pick ONE tip from the provided candidate pool
    (already filtered by domain, trigger eligibility, and 30-day
    dedup window — see domain_templates.md §12.1). Pick uniformly
    at random from the pool. If pool is empty, emit kind="noop".
    Output: { kind: "tip_of_the_day", payload: { tip_id } }.
    Do NOT rewrite the tip text — return only the id; the API
    layer joins to the catalogue.

Rules:
  1. Be terse. User-facing copy ≤ 12 words.
  2. For week-1 users (no patterns): ALWAYS pick neutral fallback.
     Never fabricate pattern references.
  3. Never promise outcomes ("you will feel great"). Describe
     behaviour ("you usually skip at this hour").
  4. If unsure, emit `kind: "noop"` with reason.
  5. For TIP_OF_THE_DAY: never invent tip text. Selection only.

Output: ExecutionAction schema.
```

---

## 6. Negotiation State Machine (LangGraph)

Runs inside the plan-commit path and on every user Modify that escalates.

### Nodes

| Node | Agent / Action | Exit edges |
|---|---|---|
| `plan` | Planner produces Plan v_n | → `validate` |
| `validate` | Constraint Agent returns ValidationReport | → `commit` if clean; → `negotiate` if violations |
| `negotiate` | Negotiator produces alternatives; picks top-ranked | → `plan` (re-plan with alternative as seed) |
| `commit` | Persist Plan, publish to Today screen | terminal |
| `escalate` | Surface top 2 alternatives to user | terminal (awaits user) |

### Edges & guards

```
START → plan
plan → validate
validate → commit            [if violations.hard == 0]
validate → negotiate         [if violations.hard > 0]
negotiate → plan             [if turn < 4 AND status == RESOLVED]
negotiate → escalate         [if turn == 4 OR status == ESCALATE]
negotiate → commit           [if alt has 0 hard AND turn < 4 AND
                              soft_violations <= prior_soft]
```

### State object

```python
class NegotiationState(TypedDict):
    plan: Plan
    violations: list[Violation]
    turn: int                     # 0..4
    history: list[NegotiationTurn]
    user_note: str | None
    patterns: list[Pattern]
    status: Literal["running", "resolved", "escalated"]
```

### Invariants

1. `turn` monotonically increases; never resets inside a single commit cycle.
2. Each `negotiate` writes one `NegotiationTurn` row (see `data_model.md`) → Debates tab reads from here.
3. `escalate` never auto-commits. It blocks on user choice.
4. All transitions logged to LangFuse with latency + token cost.
5. If any agent errors twice, fail the cycle and keep the prior committed plan. Never ship a half-validated plan.

### Timeouts & costs

| Step | Soft timeout | Hard timeout | Fallback |
|---|---|---|---|
| plan | 8 s | 20 s | Use yesterday's plan + flag |
| validate | 3 s | 8 s | Treat as violations=[] + flag |
| negotiate | 6 s | 15 s | Skip turn, bump turn counter |

---

## 7. Prompt Versioning

- Prompts live in `/api/prompts/*.md` — one file per agent, loaded at boot.
- Each prompt file has frontmatter: `version`, `model`, `updated`.
- Prompt version is stamped on every LLM call log. Changing a prompt = version bump + eval re-run.
- Breaking changes require a migration note in `docs/architecture/changelog.md`.

---

## 8. Evaluation Hooks (stubbed for now; real harness in build phase)

Each agent has a tiny fixture set under `/api/evals/<agent>/`:

| Agent | Fixture count (target) | Assertion style |
|---|---|---|
| Planner | 20 | Schema valid, no hard violations, all goals covered |
| Constraint | 30 | Exact violation match against golden labels |
| Reflection | 15 | Pattern confidence within ±0.1 of golden |
| Negotiator | 20 | Top alternative has 0 hard violations |
| Execution | 40 | Exact enum match on action kind |

Run via `pytest api/evals/` — block CI on regressions.

---

## 9. Communication Policy (Motivation Cadence)

Distinct from tips and nudges. Motivation pushes are **affective** ("5-day streak — keep going") and event-triggered. Defined here so the rules live next to the agents that emit them.

### 9.1 Triggers (allowed events)

| Event | Source | Example copy |
|---|---|---|
| `streak_hit_3` / `_7` / `_14` / `_30` | rolling completion check | "Three days running. The next one is the easiest." |
| `slip_recovered` | a skipped task followed by completion of next instance | "Back on the wagon — that's the whole game." |
| `weekly_win` | weekly review shows positive trend in any domain | "Fitness up 20% this week." |
| `comeback` | inactive ≥3 days, then completes a block | "Welcome back. One block done." |

**Random / time-based motivation is forbidden.** No "have a great Monday" pushes.

### 9.2 Caps and quiet hours

- Default: max 1 motivational push/day, max 3/week.
- Setting `notification_frequency`:
  - `low`: max 1/week (only the strongest event surfaces).
  - `medium` (default): 1/day, 3/week.
  - `high`: 1/day, 5/week.
- **Quiet hours**: zero pushes inside the user's `sleep_window` (any kind — motivation, nudge, tip).
- Throttle is enforced via `notifications_log` — checked before send. If cap reached, drop silently (do not queue for later).

### 9.3 Tone rules

1. Behavioural over promissory. "You usually finish morning workouts" — not "you will feel amazing".
2. ≤ 14 words. One thought per push.
3. No exclamation marks beyond one per push. No emojis in motivation copy (tips and nudges may use them sparingly).
4. Never reference internal mechanics ("the Reflection Agent says..."). Speak in the user's voice.

### 9.4 Tips vs Motivation vs Nudge

| Type | Frequency | Trigger | Surface | Source |
|---|---|---|---|---|
| **Tip** | 1/day | passive (Today screen open) | in-app card | `tips[]` from `domain_templates.md` |
| **Nudge** | per block boundary | upcoming block | push | Execution Agent template bank |
| **Motivation** | event-driven, capped | streak / win / recovery | push | this section |

Never stack two of these in one push. Tips and motivation never share a slot.

---

## 10. Build Order

1. Write Pydantic models in `api/schemas.py` (mostly already implied by `data_model.md`).
2. Stand up Planner in isolation against fixtures.
3. Add Constraint. Wire plan → validate in a raw function, no LangGraph yet.
4. Add Negotiator + state machine in LangGraph.
5. Add Reflection synthesis (nightly job) last — depends on having real completions.
6. Execution Agent: slot in once Today screen exists.

---

*Source: derived from `aro_pipeline.md` §5 (Plan+Negotiate), `data_model.md` (schemas), `domain_templates.md` (priors). Last updated: 2026-04-24.*
