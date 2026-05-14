# Adaptive Routine Orchestrator (ARO) — API Contract

> HTTP API surface for the ARO backend. Paired with `data_model.md` (schemas), `agent_prompts.md` (agent behaviour), `ux_plan.md` (screens that consume these routes).
> Style: REST + JSON. FastAPI. Pydantic v2 models serve as request/response schemas.
> All times are ISO-8601 UTC unless noted. All IDs are UUID v4.

---

## 0. Conventions

- **Base URL**: `/api/v1`
- **Auth**: None for MVP (single-user localhost). Add Supabase Auth via `Authorization: Bearer <jwt>` before public demo. Routes below assume `user_id` resolved from JWT; during MVP it is read from `X-User-Id` header (dev only).
- **Content type**: `application/json` for all requests + responses.
- **Errors**: RFC 7807 Problem Details.
  ```json
  { "type": "about:blank", "title": "ValidationError",
    "status": 422, "detail": "...", "instance": "/api/v1/plans" }
  ```
- **Idempotency**: POSTs that create plans/completions accept `Idempotency-Key` header.
- **Pagination**: cursor-based. Query: `?cursor=<opaque>&limit=50` (max 200). Response includes `next_cursor`.
- **Timestamps**: server-generated `created_at` / `updated_at` on every resource.
- **Soft delete**: DELETE sets `deleted_at`, does not hard-delete. List endpoints exclude soft-deleted by default; pass `?include_deleted=true` to see them.

---

## 1. Route Map (at a glance)

| Method | Path | Purpose | UX screen |
|---|---|---|---|
| POST | `/onboarding` | Submit 4-screen onboarding payload | Onboarding |
| GET | `/me` | Fetch user profile + active domains | Settings |
| PATCH | `/me` | Update profile | Settings |
| GET | `/goals` / POST / PATCH / DELETE | CRUD goals | Settings |
| GET | `/constraints` / POST / PATCH / DELETE | CRUD constraints | Settings |
| GET | `/calendar/events` / POST | Fixed events | Settings |
| GET | `/rules?domain=` | List rules (hard + soft + preferences) with disable state | Settings |
| PATCH | `/rules/{rule_id}` | Disable/enable a soft or preference rule | Settings |
| POST | `/me/pause` | Set/clear `paused_until` | Settings |
| GET | `/metrics` / POST | Time-series bodyweight + calorie target | Settings |
| GET | `/plans/today` | Today's committed plan + tip-of-the-day | Today |
| GET | `/plans` | Windowed list of plans (`since`/`until`) | Debates feed |
| GET | `/plans/{plan_id}` | Fetch a specific plan | Debates, Weekly |
| POST | `/plans/generate` | Trigger planner for horizon | Internal + manual replan |
| POST | `/plans/{plan_id}/modify` | User-initiated Modify on a block | Today → Modify |
| POST | `/plans/{plan_id}/accept` | Accept an escalated alternative | Today (escalation) |
| GET | `/plans/{plan_id}/negotiation` | Full debate transcript | Debates tab |
| POST | `/tasks/{task_id}/log` | 1-tap done/skip/partial | Today, notifications |
| POST | `/checkins` | End-of-day reflection | Reflection flow |
| GET | `/insights/latest` | Post-reflection insight card | Instant Insight |
| GET | `/insights` | List insights | Insights tab |
| GET | `/patterns` | User behavioural patterns | Insights, Weekly |
| GET | `/weekly/review` | Auto-generated weekly review | Weekly tab |
| POST | `/weekly/strategy` | Pick push/consistent/reduce | Weekly tab |
| POST | `/push/subscribe` | Register VAPID subscription | Settings |
| DELETE | `/push/subscribe/{id}` | Unsubscribe | Settings |
| GET | `/health` | Liveness | Infra |
| GET | `/ready` | Readiness (DB + Redis + Pinecone) | Infra |

---

## 2. Onboarding

### POST `/onboarding`

Single submission after onboarding screens 1, 1.5, 2, 3, 4. Idempotent per user (re-submission replaces).

**Request**
```json
{
  "domains": ["fitness", "learning", "sleep", "mental"],
  "difficulty": {
    "fitness": "medium",
    "learning": "hard",
    "sleep": "hard",
    "mental": "easy"
  },
  "reality": {
    "wake_time": "07:00",
    "work_hours": { "start": "09:30", "end": "18:00" },
    "preferred_workout_bucket": "morning",
    "budget_monthly": null,
    "bodyweight_kg": 72,
    "calorie_target": 2400,
    "fixed_commitments": [
      { "label": "Team standup", "rrule": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
        "start": "09:00", "end": "09:15" }
    ]
  },
  "past_behavior": {
    "breakers": ["late meetings", "low sleep"],
    "peak_times": ["morning"],
    "tried_before": "Habitica, never stuck"
  },
  "goals_freetext": {
    "fitness": "Run 3× a week",
    "learning": "Finish LangGraph course",
    "sleep": "Sleep 7.5h consistently",
    "mental": "Daily 10-min meditation"
  }
}
```

`difficulty` keys must be a subset of `domains`. Missing keys default to `"medium"`. Values: `"easy" | "medium" | "hard"` — see `scoring_system.md §2`. `bodyweight_kg` and `calorie_target` are optional but unlock numeric resolution for diet hard rules (`diet_protein_target`, `diet_hydration_min`, `diet_calorie_alignment`); when present, onboarding writes them as the first `user_metrics` row with `effective_date = today` and `source = 'user'` (see `data_model.md §1.18`). Subsequent updates go through `POST /metrics`, never `PATCH /me`.

**Response 201** — returns committed profile + preview plan (from Screen 4):
```json
{
  "user_id": "…",
  "domains": [...],
  "goals": [...],
  "constraints": [...],
  "preview_plan": { "plan_id": "…", "status": "preview", "blocks": [...] }
}
```

Preview plan is marked `status: "preview"` — not committed until `/plans/{id}/accept`.

---

## 3. Profile, Goals, Constraints

Standard CRUD. Schemas follow `data_model.md`.

### GET `/me`
```json
{ "user_id":"…", "domains":["fitness","learning","sleep","mental"],
  "wake_time":"07:00", "sleep_window":{"start":"23:00","end":"07:00"},
  "difficulty": { "fitness":"medium","learning":"hard","sleep":"hard","mental":"easy" },
  "current_metrics": { "effective_date":"2026-04-15", "bodyweight_kg": 72, "calorie_target": 2400 },
  "notification_frequency":"medium",
  "paused_until": null,
  "strategy_hint":"consistent" }
```

`current_metrics` is the most recent row from `user_metrics` (see `data_model.md §1.18`). To update bodyweight or calorie target, POST to `/metrics` (creates a new dated row) — do NOT PATCH `/me` for these fields. Storing them as time-series prevents silent rewrites of historical scores.

### PATCH `/me`
Partial update. Accepts `wake_time`, `sleep_window`, `notification_frequency` (`low|medium|high` — see `agent_prompts.md §9.2`), `difficulty` (partial map — only the changed domains; values: `easy|medium|hard`, see `scoring_system.md §2`).

**Body metrics are NOT accepted here** — use `POST /metrics` (time-series).

Difficulty changes are logged and surfaced in the next Weekly Review ("you switched fitness easy → hard on 2026-04-29 — penalties up 30% since"). Difficulty applies to plans generated **after** the change; today's already-generated plan keeps its `difficulty_snapshot` (see `scoring_system.md §10`).

### POST `/me/pause`

```json
{ "paused_until": "2026-05-10" }   // or null to unpause
```

Response 200: `{ "paused_until": "2026-05-10" }`. While paused: scoring suspended, streaks freeze, motivation pushes drop. See `scoring_system.md §11`.

### GET `/metrics?limit=20`

Returns recent `UserMetric` rows in reverse chronological order.

### POST `/metrics`

```json
{ "effective_date": "2026-04-29", "bodyweight_kg": 71.5, "calorie_target": 2350 }
```

Creates a new time-series row. Response 201 with the inserted row. The most recent row with `effective_date <= plan_date` is what plan generation reads.

### POST `/goals`
Body = `Goal` (minus server-generated fields). Returns 201 with `Goal`.

### POST `/constraints`
Body = `Constraint`. Hard constraints beyond the sleep default require explicit confirmation flag `"confirmed_hard": true` (guardrail against accidental over-constraining).

### POST `/calendar/events`
Manual fixed events. Calendar integration (Google) is post-MVP; for MVP this is the only path in.

### GET `/rules?domain=fitness`

Returns the rule catalogue for one domain (or all domains if omitted), joined with the user's overrides.

**Response 200**
```json
{
  "domain": "fitness",
  "hard": [
    { "id":"fit_recovery_after_intense", "text":"No back-to-back high-intensity days.",
      "rationale":"Back-to-back high-intensity days reduce next-day completion and raise injury risk.",
      "enforcement": { "kind":"spacing", "spec":{...} },
      "tier":"hard", "disabled": false, "user_toggleable": false }
  ],
  "soft": [
    { "id":"fit_no_late_workout", "text":"Avoid workouts within 2 hours of sleep.",
      "rationale":"Late-evening exertion delays sleep onset.",
      "enforcement": { "kind":"time_window", "spec":{...} },
      "tier":"soft", "disabled": false, "user_toggleable": true }
  ],
  "preferences": [
    { "id":"fit_morning_pref", "text":"Prefer morning training.",
      "rationale":"Morning workouts have higher historical completion.",
      "enforcement": { "kind":"custom", "spec":null },
      "tier":"preferences", "disabled": true, "user_toggleable": true,
      "disabled_reason":"I work nights" }
  ]
}
```

`user_toggleable` is `false` only for `hard` rules — clients should disable the toggle UI for those.

### PATCH `/rules/{rule_id}`

Disable or re-enable a `soft` or `preferences` rule. Returns 422 with `RULE_NOT_TOGGLEABLE` if `rule_id` resolves to a `hard` rule.

**Request**
```json
{ "disabled": true, "reason": "I do intermittent fasting" }
```

**Response 200**
```json
{ "rule_id":"diet_meal_spacing", "disabled":true, "updated_at":"…" }
```

---

## 4. Plans

### GET `/plans/today`

Returns today's committed plan + derived view state.

**Response 200**
```json
{
  "plan_id": "…",
  "horizon": "day",
  "date": "2026-04-24",
  "blocks": [
    { "block_id":"b1", "kind":"exercise", "start":"07:15",
      "end":"08:00", "goal_id":"g1", "status":"pending",
      "reason":"Morning slot — pattern p7 shows late workouts skipped 82% of the time" }
  ],
  "decisions": [
    { "kind":"moved", "block_id":"b1",
      "from":"19:00", "to":"07:15",
      "reason":"You skipped 3 late workouts last week" }
  ],
  "tip_of_the_day": {
    "tip_id":"fit_tip_walk",
    "text":"A 10-min walk after meals improves digestion and afternoon energy.",
    "domain":"fitness"
  },
  "weekly_pressure": {
    "sleep":   { "streak": 3, "extra_penalty": 4.2 },
    "fitness": { "streak": 0, "extra_penalty": 0.0 }
  },
  "dynamic_state": {
    "state_date": "2026-04-29",
    "multipliers": { "sleep": 1.4, "fitness": 0.7, "mental": 1.0, "learning": 1.0, "career": 1.0, "diet": 1.0 },
    "posture":     { "sleep": "pressure", "fitness": "compassion" },
    "rationale":   { "sleep": "Sleep < 7h on 3 of last 5 nights — system holding the line.",
                     "fitness": "Soreness 3 yesterday plus sleep debt — easing fitness load." }
  },
  "paused": false,
  "supersedes": "plan_2026_04_23"
}
```

The `decisions` array powers Section A of the Today screen. `tip_of_the_day` is selected by the Execution Agent (see `agent_prompts.md §5` and `domain_templates.md §12.1`); 30-day dedup is enforced via `tip_log`. May be `null` only on the very first day before any tip pool exists for the user's domains.

`weekly_pressure` is the per-domain accumulating streak penalty (`scoring_system.md §7`) — surfaced daily so the user sees it building, not just at Sunday's review. `dynamic_state` exposes today's multipliers and the Reflection Agent's posture/rationale (`scoring_system.md §5.3`); the Today screen shows the rationale on tap, the Debates tab shows the full audit. `paused` mirrors `users.paused_until` evaluated for `plan_date`; when `true`, scoring is computed for transparency but excluded from adherence aggregates.

### GET `/plans?since=2026-04-21&until=2026-05-05&status=accepted`

Windowed feed of the user's plans, used by the Debates tab to render history. Default window is the last 14 days (`until - 14 → until`); `until` defaults to today. Window may not exceed 90 days.

`status` is optional. When omitted, the response includes `accepted`, `escalated`, and `superseded` plans (the set worth inspecting); `preview` and `discarded` are excluded. Pass an explicit value (e.g. `?status=escalated`) to filter further.

**Response 200**
```json
{
  "items": [
    { "plan_id":"…", "plan_date":"2026-05-05", "status":"accepted",
      "iterations": 2, "turn_count": 6,
      "created_at":"2026-05-05T03:00:01Z", "accepted_at":"2026-05-05T03:00:01Z" },
    { "plan_id":"…", "plan_date":"2026-05-04", "status":"escalated",
      "iterations": 5, "turn_count": 12,
      "created_at":"2026-05-04T03:00:01Z", "accepted_at": null }
  ]
}
```

`turn_count` is the row count from `negotiation_turns` for the plan — it lets the Debates feed show "12 turns" without fetching transcripts. `iterations` mirrors `plans.iterations`.

### POST `/plans/generate`

Force a plan generation. Normally called by the nightly scheduler; exposed for manual replan and for onboarding preview.

**Request**
```json
{ "horizon": "day", "date": "2026-04-25",
  "strategy_hint": "consistent", "dry_run": false }
```

**Response 200** — returns the generated plan. If `dry_run: true`, returned with `status: "preview"` and not persisted as committed.

If planner fails all retries: 503 with fallback note — previous plan is kept.

### POST `/plans/{plan_id}/modify`

User tapped Modify on a block.

**Request**
```json
{ "block_id": "b1",
  "reason_hint": "cant_do_time",
  "user_note": "Dentist at 11, can we shift?" }
```

**Response 200** — either inline alternatives (cheap path) or an escalation:
```json
{
  "outcome": "alternatives",
  "alternatives": [
    { "moves":[{"block_id":"b1","new_start":"18:00","new_end":"18:45"}],
      "projected_completion": 0.54,
      "tradeoff":"Evening slot — you skip 40% of these",
      "rationale":"Pattern p7 (conf 0.82)" },
    { "moves":[{"block_id":"b1","kind":"drop"}],
      "projected_completion": 0.00,
      "tradeoff":"Goal g1 pace drops to 2/3",
      "rationale":"Skipping is low-impact this week" }
  ]
}
```

Or if Negotiator escalated:
```json
{ "outcome": "escalation", "plan_id":"…",
  "alternatives": [...],
  "message": "Two options left — pick one." }
```

### POST `/plans/{plan_id}/accept`

Commit an alternative (from modify or escalation) as the new plan. This supersedes the prior plan (immutable; new `plan_id` is issued).

**Request**
```json
{ "alternative_index": 0 }
```

**Response 201** — new committed plan.

### GET `/plans/{plan_id}/negotiation`

Full `NegotiationTurn` list for the Debates tab.

**Response 200**
```json
{ "plan_id":"…", "turns":[
  { "turn":1, "agent":"constraint", "violations":[...] },
  { "turn":1, "agent":"negotiator", "proposals":[...] },
  { "turn":2, "agent":"constraint", "violations":[] },
  { "turn":2, "agent":"negotiator", "status":"resolved" }
]}
```

---

## 5. Task Logging

### POST `/tasks/{task_id}/log`

1-tap outcome. Idempotent per `(task_id, Idempotency-Key)`.

**Request**
```json
{ "outcome": "partial", "note": null, "logged_at": "2026-04-24T15:10:00Z" }
```
`outcome` ∈ `done | skipped | partial`.

**Response 201** — returns stored `Completion`.

Logging does NOT auto-trigger replanning. Replan happens at nightly cycle or explicit `/plans/generate`.

---

## 6. Reflection & Insights

### POST `/checkins`

End-of-day reflection. Adaptive UI collapses into a single payload.

**Request**
```json
{
  "date": "2026-04-24",
  "energy": 3,
  "mood": 3,
  "answers": [
    { "q":"skip_reason", "block_id":"b1", "a":"low_energy" },
    { "q":"low_energy_cause", "a":"poor_sleep" }
  ],
  "freetext": null
}
```

**Response 201**
```json
{ "checkin_id":"…",
  "insight": { "id":"i42", "text":"You tend to skip workouts after 8 PM",
               "suggestion":"Avoid late scheduling" } }
```

Response always includes **one** insight — either a new pattern-derived one or a streak stat fallback. Never null.

### GET `/insights/latest`
Most recent insight, for the post-reflection card.

### GET `/insights?limit=20`
Paginated feed for the Insights tab.

### GET `/patterns?domain=fitness&min_confidence=0.5`
User's current behavioural patterns (from Reflection Agent synthesis).

### POST `/admin/reflection/synthesize` *(dev/demo only)*

Manually triggers the Reflection Agent synthesis job for the current user. Normally runs via the nightly scheduler (`REFLECTION_SYNTHESIS_CRON`). Exposed so the demo video can force pattern → insight generation on camera without waiting overnight.

**Request**
```json
{ "since": "2026-04-17", "dry_run": false }
```

**Response 200**
```json
{ "new_patterns": 2, "updated_patterns": 1, "retired_patterns": 0,
  "new_insights": 1 }
```

Guarded by `APP_ENV != "prod"` OR a dev admin flag. Returns 404 in prod.

---

## 7. Weekly

### GET `/weekly/review?week=2026-W17`

Auto-generated. Returns metrics + top patterns + strategy options.

**Response 200**
```json
{
  "week": "2026-W17",
  "metrics": {
    "adherence": 0.68,
    "domain_trends": { "fitness": "+0.20", "learning": "-0.10" }
  },
  "penalty_summary": {
    "net_penalty_total": 124.6,
    "by_domain": { "sleep": 64.0, "fitness": 30.2, "career": 18.4, "mental": 12.0 },
    "rewards_total": 28.5,
    "weekly_extra": { "sleep": 8.1 },
    "top_violations": [
      { "rule_id": "sleep_min_duration", "count": 4, "avg_severity": 0.34 }
    ],
    "difficulty_changes": []
  },
  "key_patterns": [ "Best output in morning", "Sundays skipped often" ],
  "strategy_options": ["push", "consistent", "reduce"]
}
```

`penalty_summary` is rolled up from `plans.scoring` and `weekly_penalty_rollup` (see `data_model.md §1.16` + `§1.17`). It powers the Weekly Review's "what cost you the most this week" panel.

### POST `/weekly/strategy`

```json
{ "week": "2026-W17", "choice": "consistent" }
```

Stored as a prior for next week's planner runs.

---

## 8. Push Notifications

### POST `/push/subscribe`

Register a VAPID subscription from the browser service worker.

**Request**
```json
{ "endpoint":"https://fcm.googleapis.com/…",
  "keys": { "p256dh":"…", "auth":"…" },
  "user_agent":"Chrome/128 Windows" }
```

**Response 201** → `{ "subscription_id": "…" }`.

### DELETE `/push/subscribe/{subscription_id}`
Revoke.

Backend sends pushes via a scheduler (APScheduler) on block boundaries + nudge heuristics. No send-on-demand endpoint in MVP.

---

## 9. Health

### GET `/health`
`200 { "status": "ok" }` — liveness only.

### GET `/ready`
Checks Postgres, Redis, Pinecone. Returns 200 if all reachable, 503 otherwise with per-dep status.

---

## 10. Error Codes (domain-specific)

| Code | HTTP | When |
|---|---|---|
| `ONBOARDING_INCOMPLETE` | 409 | Calling plan/task routes before onboarding done |
| `HARD_CONSTRAINT_BLOCKED` | 422 | Accept attempt violates a hard constraint |
| `PLAN_SUPERSEDED` | 409 | Modifying a plan that's no longer current |
| `PLANNER_UNAVAILABLE` | 503 | GPT-4o failed after retries |
| `NEGOTIATION_ESCALATED` | 200 | Not an error — surfaced as `outcome: "escalation"` |
| `PATTERN_COLD_START` | 200 | Returned with empty patterns + `cold_start: true` flag |
| `RULE_NOT_TOGGLEABLE` | 422 | PATCH `/rules/{id}` on a non-negotiable rule |

---

## 11. Rate Limits (self-imposed for cost control)

| Route | Limit |
|---|---|
| `/plans/generate` | 10/day per user |
| `/plans/{id}/modify` | 20/day per user |
| `/checkins` | 3/day per user |
| All others | 120/min per user |

Exceeded → 429 with `Retry-After`.

---

## 12. OpenAPI

FastAPI auto-generates OpenAPI at `/api/v1/openapi.json` and Swagger UI at `/api/v1/docs`. Treat this markdown doc as the human-readable contract; the generated spec is the machine-readable one.

Keep them in sync: any Pydantic model change MUST be reflected here before merging.

---

## 13. Versioning

- `/api/v1` is frozen once the demo is recorded.
- Breaking changes → `/api/v2`. Additive changes (new routes, new optional fields) stay on v1.
- Pydantic models carry a `schema_version` field where appropriate (plans, patterns) so consumers can reject unknown versions.

---

*Source: derived from `data_model.md` (resources), `ux_plan.md` (consumer screens), `agent_prompts.md` (agent outputs that land in responses). Last updated: 2026-04-24.*
