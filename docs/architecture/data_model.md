# Adaptive Routine Orchestrator (ARO) — Data Model

> Concrete storage design: Postgres schema, Pinecone index, Redis layout, and Pydantic types.
> Source of truth rules:
> - **Postgres** → all durable state (users, goals, plans, tasks, completions, reflections, negotiation logs).
> - **Pinecone** → embeddings only (never the source of truth for any fact).
> - **Redis** → ephemeral today-state + event bus (≤ 72h TTL).

---

## 0. Design Rules

1. **Every LLM-written artefact is stored raw** (plan JSON, negotiation turns, reflection insights). No lossy projections of agent output.
2. **UUIDs everywhere**, never autoincrement ints — multi-device + future-safe.
3. **All timestamps UTC in storage, user-local only in render.** Each user row carries `tz`.
4. **Soft delete via `deleted_at`** on rows a user can remove; hard-delete only for internal/system rows.
5. **Pinecone is derivable** — if it blows up, we can re-embed from Postgres.
6. **No PII in Pinecone metadata** — only IDs and categorical tags. Free-text stays in Postgres.

---

## 1. Postgres Schema

Single MVP user model (no auth yet per UX decision), but `user_id` is still used everywhere so adding auth later is a no-op.

### 1.1 `users`

```sql
CREATE TABLE users (
  id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tz                     TEXT NOT NULL DEFAULT 'Asia/Kolkata',
  wake_time              TIME NOT NULL,
  sleep_window           TSTZRANGE,             -- target in-bed → wake
  domains                TEXT[] NOT NULL,       -- subset of ['fitness','diet','learning','sleep','career','mental']
  difficulty             JSONB NOT NULL DEFAULT '{}'::jsonb,
                                                -- per-domain difficulty: {"fitness":"medium","sleep":"hard",...}
                                                -- values: 'easy' | 'medium' | 'hard' (scoring_system.md §2)
                                                -- domains absent from this map default to 'medium'
  notification_frequency TEXT NOT NULL DEFAULT 'medium'   -- 'low' | 'medium' | 'high' — see agent_prompts.md §9.2
                         CHECK (notification_frequency IN ('low','medium','high')),
  paused_until           DATE,                  -- NULL = active. Scoring suspended; streaks freeze; pushes drop. scoring_system.md §11
  onboarding_done        BOOL NOT NULL DEFAULT FALSE,
  created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 1.2 `goals`

```sql
CREATE TABLE goals (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  domain          TEXT NOT NULL,                -- 'fitness' | 'diet' | ...
  title           TEXT NOT NULL,
  horizon         TEXT NOT NULL,                -- 'day' | 'week' | 'month' | 'quarter'
  priority        INT NOT NULL CHECK (priority BETWEEN 1 AND 5),
  success_metric  TEXT,
  active          BOOL NOT NULL DEFAULT TRUE,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  deleted_at      TIMESTAMPTZ
);
CREATE INDEX idx_goals_user_active ON goals(user_id) WHERE active AND deleted_at IS NULL;
```

### 1.3 `constraints`

```sql
CREATE TABLE constraints (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind        TEXT NOT NULL,                    -- 'sleep' | 'budget' | 'fixed_event' | 'energy' | 'custom'
  spec        JSONB NOT NULL,                   -- kind-specific payload
  hard        BOOL NOT NULL DEFAULT FALSE,
  source      TEXT NOT NULL DEFAULT 'user',     -- 'user' | 'template' | 'calendar'
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  deleted_at  TIMESTAMPTZ
);
CREATE INDEX idx_constraints_user ON constraints(user_id) WHERE deleted_at IS NULL;
```

### 1.4 `calendar_events`

```sql
CREATE TABLE calendar_events (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  external_id TEXT,                             -- Google Calendar event id
  title       TEXT,
  starts_at   TIMESTAMPTZ NOT NULL,
  ends_at     TIMESTAMPTZ NOT NULL,
  source      TEXT NOT NULL DEFAULT 'manual',   -- 'google' | 'ics' | 'manual'
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_cal_user_range ON calendar_events(user_id, starts_at, ends_at);
CREATE UNIQUE INDEX idx_cal_external ON calendar_events(user_id, external_id) WHERE external_id IS NOT NULL;
```

### 1.5 `plans`

Every planning cycle produces one `plans` row. Plans are immutable once finalized — modifications create a new plan.

```sql
CREATE TABLE plans (
  id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id               UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  plan_date             DATE NOT NULL,          -- the day the plan is for
  status                TEXT NOT NULL,          -- 'draft' | 'accepted' | 'escalated' | 'superseded'
  blocks                JSONB NOT NULL,         -- list[Block]
  decisions             JSONB NOT NULL,         -- list[Decision] — "what changed and why" (UX Section 2A)
  supersedes            UUID REFERENCES plans(id),
  iterations            INT NOT NULL DEFAULT 0,
  plan_version          TEXT NOT NULL,          -- sha256(rules_catalogue_version | difficulty_snapshot | overrides_snapshot)
                                                --   stable bytes for stable inputs; lets audit trail prove
                                                --   "this plan was scored under this exact config" (scoring_system.md §10)
  paused                BOOL NOT NULL DEFAULT FALSE,  -- copied from users.paused_until check at generation time;
                                                     -- if true, scoring is computed for transparency but excluded
                                                     -- from adherence aggregates (scoring_system.md §11)
  created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  accepted_at           TIMESTAMPTZ
);
CREATE INDEX idx_plans_user_date ON plans(user_id, plan_date DESC);
CREATE UNIQUE INDEX idx_plans_active ON plans(user_id, plan_date) WHERE status = 'accepted';
```

### 1.6 `negotiation_turns`

One row per agent turn in the negotiation loop. Powers the Debates tab and the portfolio demo.

```sql
CREATE TABLE negotiation_turns (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  plan_id         UUID NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
  iteration       INT NOT NULL,
  agent           TEXT NOT NULL,                -- 'planner' | 'constraint' | 'reflection' | 'negotiator'
  model           TEXT NOT NULL,                -- 'gpt-4o' | 'llama-3.3-70b-versatile' | ...
  input_state     JSONB NOT NULL,
  output          JSONB NOT NULL,
  latency_ms      INT,
  tokens_in       INT,
  tokens_out      INT,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_neg_plan ON negotiation_turns(plan_id, iteration, created_at);
```

> **Status location**: the negotiation-loop status (`running` | `resolved` | `escalated`) used by the LangGraph state machine (see `agent_prompts.md §6`) lives inside `output` JSONB at `output.status`, NOT as a column. Query via `output->>'status'`. A partial index `(plan_id) WHERE output->>'status' = 'running'` can be added if the Debates tab gets slow; skip for MVP.

### 1.7 `tasks`

The Execution Agent materialises each accepted `Block` into a `task`.

```sql
CREATE TABLE tasks (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  plan_id         UUID NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
  block_index     INT NOT NULL,                 -- position within plan.blocks
  goal_id         UUID REFERENCES goals(id),
  kind            TEXT NOT NULL,                -- matches Block.kind
  starts_at       TIMESTAMPTZ NOT NULL,
  ends_at         TIMESTAMPTZ NOT NULL,
  title           TEXT NOT NULL,
  status          TEXT NOT NULL DEFAULT 'scheduled',  -- 'scheduled'|'done'|'skipped'|'partial'|'superseded'
  completed_at    TIMESTAMPTZ
);
CREATE INDEX idx_tasks_user_day ON tasks(user_id, starts_at);
CREATE INDEX idx_tasks_plan ON tasks(plan_id, block_index);
```

### 1.8 `completions`

Granular event log for every status change. Never mutate — append only.

```sql
CREATE TABLE completions (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id         UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status          TEXT NOT NULL,                -- 'done' | 'skipped' | 'partial'
  reason          TEXT,                         -- from reflection branching (e.g., 'low_energy')
  follow_up       TEXT,                         -- nested reason (e.g., 'poor_sleep')
  note            TEXT,                         -- optional free text
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_completions_user_time ON completions(user_id, created_at DESC);
```

### 1.9 `checkins`

End-of-day reflection row. One per user per day.

```sql
CREATE TABLE checkins (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  checkin_date DATE NOT NULL,
  energy      INT CHECK (energy BETWEEN 1 AND 4),    -- emoji scale 😴🙂⚡🔥
  mood        INT CHECK (mood BETWEEN 1 AND 4),      -- 😣😐🙂😄
  soreness    INT CHECK (soreness BETWEEN 0 AND 4),  -- 0=none, 4=severe — feeds fit_injury_guard
  stress      INT CHECK (stress BETWEEN 0 AND 4),    -- 0=none, 4=severe — feeds mental_overload_guard
  note        TEXT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX idx_checkins_user_day ON checkins(user_id, checkin_date);
```

### 1.10 `insights`

Natural-language behavioural findings produced by the nightly Reflection Job. Read by the Planner (RAG prior) and shown in the Insights tab.

> **Pattern → Insight pipeline**: `domain_patterns` (§1.11) is the raw, RAG-retrievable layer written by the Reflection Agent's synthesis mode (see `agent_prompts.md §3`). `insights` is the **user-facing projection**: the nightly job (and the post-checkin cheap path) picks the top 1–3 patterns by `confidence * weight`, formats them into `body` + `suggestion`, and writes a row here. A pattern can back multiple insights over time; an insight is immutable once written (superseded by `active=false`). `POST /checkins` always returns one insight — either freshly written from this pipeline or a streak-stat fallback.

```sql
CREATE TABLE insights (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  body            TEXT NOT NULL,                -- "You skip 8/8 workouts after 20:00"
  suggestion      TEXT,                         -- "Avoid late scheduling"
  domain          TEXT,                         -- null = cross-domain
  confidence      REAL NOT NULL,                -- 0..1
  evidence_ids    UUID[] NOT NULL,              -- completions backing this
  active          BOOL NOT NULL DEFAULT TRUE,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  expires_at      TIMESTAMPTZ
);
CREATE INDEX idx_insights_user_active ON insights(user_id) WHERE active;
```

### 1.11 `domain_patterns` (seed + user-derived)

Merged table. `user_id = '00000000-...'` for seed (template) patterns; real user UUID for user-derived patterns.

```sql
CREATE TABLE domain_patterns (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     UUID NOT NULL,                    -- all-zeroes UUID = seed
  domain      TEXT NOT NULL,
  body        TEXT NOT NULL,
  weight      REAL NOT NULL DEFAULT 1.0,        -- decays for seed over 30 days
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_patterns_user_domain ON domain_patterns(user_id, domain);
```

### 1.12 `user_rule_overrides`

Disabled `soft` or `preferences` rules per user. **Only** soft and preference rules can be overridden — hard rules are template-locked (see `domain_templates.md §12`).

```sql
CREATE TABLE user_rule_overrides (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  domain        TEXT NOT NULL,                  -- 'fitness' | 'diet' | 'learning' | 'sleep' | 'career' | 'mental'
  rule_id       TEXT NOT NULL,                  -- stable id from domain_templates.md (e.g. 'diet_meal_spacing')
  tier          TEXT NOT NULL,                  -- 'soft' | 'preferences' (denormalised for query speed)
  disabled      BOOL NOT NULL DEFAULT TRUE,
  reason        TEXT,                           -- optional user note
  created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CHECK (tier IN ('soft','preferences'))
);
CREATE UNIQUE INDEX idx_rule_override_unique ON user_rule_overrides(user_id, rule_id);
CREATE INDEX idx_rule_override_user_domain ON user_rule_overrides(user_id, domain);
```

> Application layer guards: reject inserts where `rule_id` resolves to a `hard` rule. Bad ids reject at write time, not load time. The `tier` column is populated from the catalogue at insert and re-validated at read; it must always agree with the template.

### 1.13 `tip_log`

Tracks which tip was shown to which user on which day. Drives the 30-day dedup window for tip-of-the-day selection (`domain_templates.md §12.1`).

```sql
CREATE TABLE tip_log (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  tip_id      TEXT NOT NULL,                    -- stable id from domain_templates.md
  domain      TEXT NOT NULL,
  shown_on    DATE NOT NULL,                    -- user-local date
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX idx_tip_log_user_day ON tip_log(user_id, shown_on);
CREATE INDEX idx_tip_log_user_recent ON tip_log(user_id, shown_on DESC);
```

### 1.14 `notifications_log`

Throttle source for the Communication Policy (`agent_prompts.md §9.2`). Every push attempt — whether sent or dropped by cap — is logged.

```sql
CREATE TABLE notifications_log (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind          TEXT NOT NULL,                  -- 'nudge' | 'motivation' | 'tip'
  trigger_event TEXT,                           -- 'streak_hit_3' | 'slip_recovered' | 'block_boundary' | ...
  sent          BOOL NOT NULL,                  -- false = dropped by cap or quiet hours
  drop_reason   TEXT,                           -- 'cap_daily' | 'cap_weekly' | 'quiet_hours' | null
  body_preview  TEXT,                           -- first 80 chars; for debugging
  created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_notif_user_kind_time ON notifications_log(user_id, kind, created_at DESC);
```

> Cap check is a count over `(user_id, kind='motivation', sent=true, created_at >= now()-1d)` and `... >= now()-7d`. Quiet-hours check compares `created_at` (in user tz) to `users.sleep_window`.

### 1.15 `daily_dynamic_state`

Daily-recomputed dynamic multipliers per domain, driving the scoring layer's `dynamic_state_multiplier` (see `scoring_system.md §5`). One row per user per day. Computed by a 04:00 user-local scheduler job from the trailing 7–14 day window of completions, check-ins, and sleep.

```sql
CREATE TABLE daily_dynamic_state (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id           UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  state_date        DATE NOT NULL,
  multipliers       JSONB NOT NULL,                 -- final per-domain multipliers, e.g. {"sleep":1.4,"fitness":0.7,...}
  rules_base        JSONB NOT NULL,                 -- per-domain rules-base contribution before LLM adjust (scoring_system.md §5.2.1)
  llm_adjust        JSONB NOT NULL DEFAULT '{}'::jsonb,  -- per-domain {-0.5..+0.5} from Reflection Agent Mode C; {} on failure
  posture           JSONB NOT NULL DEFAULT '{}'::jsonb,  -- per-domain "compassion"|"neutral"|"pressure" from LLM
  rationale         JSONB NOT NULL DEFAULT '{}'::jsonb,  -- per-domain 1-2 sentence explanation; surfaced in Debates tab
  signals           JSONB NOT NULL DEFAULT '{}'::jsonb,  -- per-domain list[str] of triggering signals (audit)
  triggers          JSONB NOT NULL,                 -- list of rules-base {trigger_id, applied_to, delta} for audit
  reflection_failed BOOL NOT NULL DEFAULT FALSE,    -- true if LLM call failed/timed-out; multiplier degraded to rules_base only
  computed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX idx_dyn_state_user_day ON daily_dynamic_state(user_id, state_date);
```

> Each `multipliers[domain]` is clamped to **[0.5, 2.0]** before write (tightened from earlier 2.5; see `scoring_system.md §5.2`). Plan generation reads this row; never recomputes inline. The `rationale` field is what surfaces in the Debates tab as "why your penalties were softer today" — never user-invented, always logged.

### 1.16 `weekly_penalty_rollup`

Accumulated weekly correction (`scoring_system.md §7`). One row per user per ISO week per domain.

```sql
CREATE TABLE weekly_penalty_rollup (
  id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  iso_week            TEXT NOT NULL,               -- 'YYYY-Www', e.g. '2026-W17'
  domain              TEXT NOT NULL,
  streak_violations   INT NOT NULL DEFAULT 0,      -- count of bad days in the running streak
  extra_penalty       NUMERIC(8,2) NOT NULL DEFAULT 0,  -- streak_violations ^ 1.3 when >1
  last_violation_date DATE,
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX idx_weekly_pen_unique ON weekly_penalty_rollup(user_id, iso_week, domain);
CREATE INDEX idx_weekly_pen_user_recent ON weekly_penalty_rollup(user_id, iso_week DESC);
```

### 1.17 `plans.scoring` (column on existing `plans` table)

Add a `scoring` JSONB column to `plans` (§1.5) storing the breakdown that produced the committed plan. Append to that section's CREATE TABLE in the next migration:

```sql
ALTER TABLE plans ADD COLUMN scoring JSONB;
-- Shape (scoring_system.md §10, §12):
-- {
--   net_penalty: float,                    -- raw, signed (negative when rewards exceed penalties)
--   max_possible_penalty: float,           -- this plan if every rule were maximally violated under current diff/dyn
--   adherence_pct: float,                  -- 1 - net/max, clamped [0,1] — cross-user-comparable metric
--   hard_violations: int,
--   soft_violations: int,
--   rewards: float,
--   breakdown: [{rule_id, severity, base_penalty,
--                category_multiplier, difficulty_multiplier,
--                dynamic_state_multiplier, penalty}, ...],
--   difficulty_snapshot: {fitness:"medium", sleep:"hard", ...},  -- frozen at plan generation
--   overrides_snapshot: [rule_id, ...],                           -- disabled soft/preference rules at generation
--   dynamic_state_id: UUID,
--   scoring_config_version: text,
--   plan_version: text                     -- matches plans.plan_version; same hash inputs
-- }
```

Used by `/weekly/review` to replay numbers without recomputing, and by Debates tab to show why an alternative was picked. **The snapshot fields are what make scores stable**: a difficulty change Wednesday does not retroactively rescore Tuesday's plan.

### 1.18 `user_metrics` (time-series body / target)

Body weight and calorie target change over time. Storing them as columns on `users` would silently rewrite history. Time-series instead.

```sql
CREATE TABLE user_metrics (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  effective_date  DATE NOT NULL,                 -- date these values became active
  bodyweight_kg   NUMERIC(5,2),                  -- optional; resolves diet target rules
  calorie_target  INT,                           -- optional; cut/maintain/bulk numeric resolution
  source          TEXT NOT NULL DEFAULT 'user',  -- 'user' | 'import' | 'system'
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_metrics_user_date ON user_metrics(user_id, effective_date DESC);
```

> Resolution: at plan generation time, the planner reads the most recent `user_metrics` row with `effective_date <= plan_date`. Diet rules (`diet_protein_target`, `diet_hydration_min`, `diet_calorie_alignment`) use these values to compute their concrete numeric targets. NULL row or empty table → those rules degrade to advisory (no severity emitted).

### 1.19 `push_subscriptions` (Web Push / VAPID)

Stores the per-browser VAPID subscription tuples the scheduler needs to deliver block-boundary nudges. The frontend service worker generates these via the Push API; the backend POSTs encrypted payloads to `endpoint` using the subscriber's `p256dh` + `auth` keys.

```sql
CREATE TABLE push_subscriptions (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  endpoint        TEXT NOT NULL,                 -- FCM/APNs/Mozilla URL
  p256dh          TEXT NOT NULL,                 -- public key (base64url)
  auth            TEXT NOT NULL,                 -- auth secret (base64url)
  user_agent      TEXT,                          -- "Chrome/128 Windows" — for revoke UI
  active          BOOLEAN NOT NULL DEFAULT TRUE,
  last_success_at TIMESTAMPTZ,                   -- updated by sender on 2xx
  last_error      TEXT,                          -- last 4xx/5xx response body
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  revoked_at      TIMESTAMPTZ
);
CREATE UNIQUE INDEX idx_push_user_endpoint
  ON push_subscriptions(user_id, endpoint)
  WHERE revoked_at IS NULL;
CREATE INDEX idx_push_user_active
  ON push_subscriptions(user_id) WHERE active AND revoked_at IS NULL;
```

> Lifecycle: re-subscribing from the same browser upserts on the partial unique index. When the sender receives `410 Gone` from the push service (browser uninstalled / user denied), it sets `active=false` and `revoked_at=NOW()` so we stop hammering dead endpoints. `DELETE /push/subscribe/{id}` does the same — soft-delete only, never hard-delete (preserves `notifications_log` join history).

### 1.20 ER diagram (logical)

```
users ──┬── goals
        ├── constraints
        ├── calendar_events
        ├── plans (with .scoring) ──┬── negotiation_turns
        │                          └── tasks ── completions
        ├── checkins (energy, mood, soreness, stress)
        ├── insights
        ├── domain_patterns
        ├── user_rule_overrides
        ├── tip_log
        ├── notifications_log
        ├── daily_dynamic_state
        ├── weekly_penalty_rollup
        ├── user_metrics  (time-series bodyweight / calorie_target)
        └── push_subscriptions  (VAPID; soft-revoked on 410 Gone)
```

---

## 2. Pinecone Index

**One index**, `aro`, 1536 dimensions (`text-embedding-3-small`), cosine metric, serverless.

### 2.1 Namespaces

| Namespace      | Contents                                                | Source                          |
|----------------|---------------------------------------------------------|---------------------------------|
| `seed`         | Domain seed patterns (shipped with app)                 | `domain_patterns` where user_id = zeros |
| `user:<uuid>`  | User-derived patterns, completions, reflections         | nightly reflection job          |

### 2.2 Metadata schema (filter-first retrieval)

```json
{
  "user_id":     "uuid",
  "kind":        "completion | reflection | pattern | insight",
  "domain":      "fitness | diet | learning | sleep | career | mental | cross",
  "goal_id":     "uuid | null",
  "time_bucket": "morning | afternoon | evening | night",
  "completed":   true | false,
  "date":        "YYYY-MM-DD",
  "weight":      0.0
}
```

**Rule**: every query filters by `user_id` and at least one of `{domain, kind, time_bucket}` before semantic match. Pure semantic retrieval on behavioural data is noisy and unreliable — filters first.

### 2.3 Retention

- Vectors older than 90 days get compacted into monthly summary vectors and the originals deleted.
- Compaction is a nightly job, idempotent on date windows.

---

## 3. Redis Layout

All keys scoped under `aro:` (Adaptive Routine Orchestrator). TTLs enforce the ≤ 72h rule.

> **Prefix handling**: the patterns below show the **on-wire** key form, already including the `aro:` prefix. The `REDIS_KEY_PREFIX` env var in `project_setup.md` is the single source of that prefix — the Redis client applies it once via a key builder helper. Callers pass keys like `user:<uid>:today:plan` and the helper prepends `aro:`. Do NOT hardcode `aro:` in call sites; that would double-prefix.

| Key pattern                        | Type   | TTL   | Purpose                                  |
|------------------------------------|--------|-------|------------------------------------------|
| `aro:user:<uid>:today:plan`         | JSON   | 36h   | Accepted plan for today (fast read)      |
| `aro:user:<uid>:today:tasks`        | Hash   | 36h   | `task_id → status`                       |
| `aro:user:<uid>:today:completions`  | List   | 36h   | Append-only log of status events         |
| `aro:user:<uid>:checkin:draft`      | JSON   | 12h   | In-flight reflection answers             |
| `aro:stream:ingest`                 | Stream | 72h   | `goals.updated`, `calendar.synced`, etc. |
| `aro:stream:plan_events`            | Stream | 72h   | `plan.accepted`, `task.completed`, ...   |
| `aro:lock:plan:<uid>:<date>`        | String | 5m    | Prevent duplicate planning cycles        |

---

## 4. Pydantic Types (API surface)

Kept minimal — match schema, no extra abstractions.

```python
from pydantic import BaseModel, Field
from datetime import datetime, date
from uuid import UUID
from typing import Literal

Domain   = Literal["fitness","diet","learning","sleep","career","mental"]
RuleTier = Literal["hard","soft","preferences"]
Horizon  = Literal["day","week","month","quarter"]
BlockKind = Literal["deep_work","shallow","exercise","meal","meal_prep",
                    "grocery","sleep","wind_down","nap","meeting","admin",
                    "networking","review","rest","mental_offload",
                    "mindfulness","social","reflection"]

class Goal(BaseModel):
    id: UUID
    domain: Domain
    title: str
    horizon: Horizon
    priority: int = Field(ge=1, le=5)
    success_metric: str | None = None

class Constraint(BaseModel):
    id: UUID
    kind: Literal["sleep","budget","fixed_event","energy","custom"]
    spec: dict
    hard: bool = False

class Block(BaseModel):
    start: datetime
    end: datetime
    kind: BlockKind
    goal_id: UUID | None = None
    title: str
    reason: str                           # why this block is here (shown on tap)
    tags: list[str] = []                  # free-form labels — e.g. 'top_task' for career_top_task_progress
    intensity: Literal["low","medium","high"] | None = None
                                          # required by fitness recovery / load rules; null for non-exercise blocks

class Decision(BaseModel):                # UX Section 2A — "what changed and why"
    change: str                           # "Workout moved to 11 AM"
    reason: str                           # "You skipped 3 late workouts last week"

class Violation(BaseModel):
    block_index: int
    constraint_id: UUID
    severity: Literal["soft","hard"]
    message: str

class Insight(BaseModel):                 # reflection-agent output item
    body: str
    evidence_kind: Literal["pattern","completion","checkin"]
    weight: float

class NegotiationTurn(BaseModel):
    iteration: int
    agent: Literal["planner","constraint","reflection","negotiator"]
    output: dict

class Plan(BaseModel):
    id: UUID
    plan_date: date
    status: Literal["draft","accepted","escalated","superseded"]
    blocks: list[Block]
    decisions: list[Decision]
    iterations: int

class Task(BaseModel):
    id: UUID
    plan_id: UUID
    block_index: int
    goal_id: UUID | None
    kind: BlockKind
    starts_at: datetime
    ends_at: datetime
    title: str
    status: Literal["scheduled","done","skipped","partial","superseded"]

class Completion(BaseModel):
    task_id: UUID
    status: Literal["done","skipped","partial"]
    reason: str | None = None
    follow_up: str | None = None
    note: str | None = None

class CheckIn(BaseModel):
    checkin_date: date
    energy: int = Field(ge=1, le=4)
    mood: int = Field(ge=1, le=4)
    soreness: int | None = Field(default=None, ge=0, le=4)
    stress: int | None = Field(default=None, ge=0, le=4)
    note: str | None = None

# --- Rules & Tips (domain_templates.md §11, §12) ---

RuleEnforcementKind = Literal["time_window","spacing","forbid_kind","forbid_tag","custom"]

class RuleEnforcement(BaseModel):
    kind: RuleEnforcementKind
    spec: dict | None = None                  # null = advisory; Constraint Agent skips machine check

class Rule(BaseModel):
    id: str                                    # stable across template versions
    text: str
    rationale: str
    enforcement: RuleEnforcement
    tier: RuleTier                             # 'hard' | 'soft' | 'preferences'
    disabled: bool = False                     # populated from user_rule_overrides at request time
                                               # always False when tier == 'hard'

class DomainRules(BaseModel):
    domain: Domain
    hard:        list[Rule]                    # template-locked
    soft:        list[Rule]                    # user-toggleable; emits violations
    preferences: list[Rule]                    # user-toggleable; never emits violations

class Tip(BaseModel):
    id: str
    text: str
    trigger: str | None = None                 # null = eligible any day

class RuleOverrideIn(BaseModel):               # POST/PATCH body
    rule_id: str
    disabled: bool = True
    reason: str | None = None

class TipOfTheDay(BaseModel):
    tip_id: str
    text: str                                  # joined from catalogue
    domain: Domain

# --- Scoring (scoring_system.md) ---

DifficultyLevel = Literal["easy","medium","hard"]

class Difficulty(BaseModel):                   # users.difficulty
    fitness: DifficultyLevel = "medium"
    diet: DifficultyLevel = "medium"
    learning: DifficultyLevel = "medium"
    sleep: DifficultyLevel = "medium"
    career: DifficultyLevel = "medium"
    mental: DifficultyLevel = "medium"

Posture = Literal["compassion","neutral","pressure"]

class DynamicState(BaseModel):                 # daily_dynamic_state row
    state_date: date
    multipliers: dict[Domain, float]           # each clamped to [0.5, 2.0]
    rules_base: dict[Domain, float]            # deterministic contribution before LLM adjust
    llm_adjust: dict[Domain, float]            # ∈ [-0.5, +0.5] from Reflection Agent Mode C; 0.0 on failure
    posture: dict[Domain, Posture]
    rationale: dict[Domain, str]               # surfaced in Debates tab
    signals: dict[Domain, list[str]]
    triggers: list[dict]                       # rules-base audit trail
    reflection_failed: bool = False

class DomainStateAdjustment(BaseModel):        # Reflection Agent Mode C output, per domain
    domain: Domain
    adjustment: float = Field(ge=-0.5, le=0.5)
    posture: Posture
    rationale: str
    signals: list[str]

class ScoredViolation(BaseModel):              # Constraint Agent output, post-scoring-layer
    source: Literal["constraint","rule_hard","rule_soft"]
    rule_id: str | None
    block_index: int | None
    severity: float                            # ≤ HARD_SEVERITY_CAP=3.0 for hard, ≤1 for soft
    base_penalty: float                        # from scoring_system.md §6
    category_multiplier: float
    difficulty_multiplier: float
    dynamic_state_multiplier: float
    penalty: float                             # the product
    detail: str

class PlanScoring(BaseModel):                  # plans.scoring JSONB shape
    net_penalty: float                         # raw; can be negative when rewards exceed penalties
    max_possible_penalty: float                # this plan if every rule maximally violated
    adherence_pct: float = Field(ge=0, le=1)   # 1 - net/max — cross-user-comparable
    hard_violations: int
    soft_violations: int
    rewards: float
    breakdown: list[ScoredViolation]
    difficulty_snapshot: dict[Domain, DifficultyLevel]   # frozen at generation
    overrides_snapshot: list[str]                        # disabled rule_ids at generation
    dynamic_state_id: UUID
    scoring_config_version: str
    plan_version: str                          # matches plans.plan_version

class UserMetric(BaseModel):                   # user_metrics row (§1.18)
    effective_date: date
    bodyweight_kg: float | None = None
    calorie_target: int | None = None
    source: Literal["user","import","system"] = "user"

class PauseRequest(BaseModel):                 # PATCH /me subset / dedicated pause endpoint
    paused_until: date | None                  # null = unpause
```

---

## 5. Data Retention & Privacy

| Data                 | Retention            | Notes                                        |
|----------------------|----------------------|----------------------------------------------|
| `users`              | forever              | solo MVP                                     |
| `goals`, `constraints` | forever (soft-deleted) | audit trail                                 |
| `plans`, `tasks`     | 1 year hot, then archive to cold storage    |                 |
| `negotiation_turns`  | 90 days hot          | archival optional; demo purposes only        |
| `completions`        | forever              | core behavioural signal                      |
| `checkins`           | forever              |                                              |
| `insights`           | expire when superseded or after 180 days |                             |
| `user_rule_overrides`| forever              | small; tied to user lifecycle                |
| `tip_log`            | 120 days             | only the last 30 days are queried; older rows are pruneable |
| `notifications_log`  | 30 days              | throttle window only needs 7 days; keep 30 for debugging   |
| `daily_dynamic_state`| 90 days              | recent state for plan reads; older rows are pruneable      |
| `weekly_penalty_rollup` | 1 year            | feeds Weekly Review history                                |
| `user_metrics`       | forever              | time-series; small; needed for historical plan score replay |
| Pinecone vectors     | compact at 90 days   | see §2.3                                     |
| Redis                | ≤ 72h TTL            | never durable                                |

No third-party data sharing. LLM providers see prompt contents only — never user IDs in the prompt body.

---

## 6. Migrations

- Use **Alembic** for Postgres migrations.
- Every table starts with an `initial.py` migration at repo init.
- Never hand-edit the DB in prod; always via migration.
- Pinecone is schemaless (metadata only) — no migration tool needed; version via a `schema_version` metadata field.

---

## 7. Seed Data (first boot)

On boot, `/api/seed.py` idempotently inserts:
1. Domain seed patterns from `/api/domains/*.yaml` into `domain_patterns` + Pinecone `seed` namespace.
2. A single `users` row from `.env` (`MVP_USER_ID`) — single-user MVP.
3. Sanity goals/constraints only if `SEED_DEMO_DATA=true` (dev only).

---

## 8. Open Questions (flag, don't block)

1. **Event sourcing vs current-state tables** — current design is current-state + append-only `completions` + append-only `negotiation_turns`. Good enough for solo MVP.
2. **Supabase vs self-hosted Postgres** — Supabase free tier is fine until auth is added; then also get auth "for free". Worth revisiting at Week 3.
3. **Pinecone vs pgvector** — pgvector would consolidate stores and remove a SaaS dependency. Skipping for MVP (portfolio benefits from showing Pinecone), reconsider if cost ever matters.

---

*Pairs with `aro_pipeline.md` (architecture) and `domain_templates.md` (domain seed). Last updated: 2026-04-29.*
