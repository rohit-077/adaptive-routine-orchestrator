# Adaptive Routine Orchestrator (ARO) — Architecture & Pipeline

> Complete end-to-end architecture for **ARO** (originally shortlisted as P2 — Autonomous Life Ops System — in `docs/research/shortlisted_projects.md`).
> Scope: data model, agent graph, memory design, serving, ops, evaluation, and build order.

---

## 1. High-Level Pipeline

```
[Ingest] → [Memory / Retrieval] → [Plan + Negotiate] → [Execute] → [Reflect]
    ▲                                                                   │
    └─────────────────────── feedback loop ─────────────────────────────┘
```

Five stages. Each stage maps to a distinct LangGraph node-set. Only the **Plan + Negotiate** stage is cyclic; the rest are DAGs.

The architectural thesis: planning ≠ constraint enforcement ≠ reflection ≠ execution. Each is a separate cognitive task with its own role prompt, output schema, and failure mode. The *negotiation* between them is where intelligence lives.

---

## 2. System Architecture Diagram

```
                         ┌────────────────────────────────┐
                         │         FastAPI Gateway        │
                         │ /goals /calendar /checkin /... │
                         └──────────────┬─────────────────┘
                                        │
                          ┌─────────────┴─────────────┐
                          ▼                           ▼
                  ┌───────────────┐          ┌────────────────┐
                  │  Postgres     │          │  Redis Streams │
                  │ (source of    │          │ (event bus +   │
                  │  truth)       │          │  short-term)   │
                  └───────┬───────┘          └────────┬───────┘
                          │                           │
                          ▼                           ▼
                  ┌────────────────────────────────────────┐
                  │          Memory Agent                  │
                  │   short-term (Redis) + long-term       │
                  │   (Pinecone + Postgres aggregates)     │
                  └───────┬────────────────────────┬───────┘
                          │                        │
                          ▼                        │
                ┌──────────────────┐               │
                │  Planner Agent   │◄──────────────┤ RAG: past performance
                └────────┬─────────┘               │
                         │                         │
                         ▼                         │
                ┌──────────────────┐               │
                │ Constraint Agent │               │
                └────────┬─────────┘               │
                         │                         │
                         ▼                         │
                ┌──────────────────┐               │
                │ Reflection Agent │◄──────────────┤ RAG: behaviour patterns
                └────────┬─────────┘               │
                         │                         │
                         ▼                         │
                ┌──────────────────┐               │
                │ Negotiator Agent │── revise ─────┘ (loop)
                └────────┬─────────┘
                         │ accept
                         ▼
                ┌──────────────────┐
                │ Execution Agent  │── tasks → scheduler → notifications
                └────────┬─────────┘
                         │ completions
                         ▼
                ┌──────────────────┐
                │ Reflection Job   │── nightly, updates long-term memory
                └──────────────────┘
```

---

## 3. Stage 1 — Ingest

### Inputs
- **Goals** — free text, normalized to structured `Goal` (title, horizon, priority, success metric).
- **Calendar** — Google Calendar API / ICS pull.
- **Habits & constraints** — sleep window, budget, fixed commitments, energy profile.
- **Daily check-ins** — mood, energy, yesterday's completion deltas.

### Pipeline
1. FastAPI endpoints: `POST /goals`, `POST /calendar/sync`, `POST /checkin`, `POST /constraints`.
2. Pydantic v2 validation → canonical schemas (`Goal`, `Event`, `Constraint`, `CheckIn`).
3. Write-through: Postgres (source of truth) + publish `ingest.updated` to Redis Streams.
4. Consumer triggers embedding refresh into Pinecone.

### Schemas (sketch)

```python
class Goal(BaseModel):
    id: UUID
    title: str
    horizon: Literal["day","week","month","quarter","year"]
    priority: int          # 1 (highest) .. 5
    success_metric: str

class Constraint(BaseModel):
    id: UUID
    kind: Literal["sleep","budget","fixed_event","energy","custom"]
    spec: dict             # kind-specific payload
    hard: bool             # hard = inviolable; soft = negotiable

class Block(BaseModel):    # unit of a plan
    start: datetime
    end: datetime
    goal_id: UUID | None
    kind: Literal["deep_work","shallow","rest","exercise","social","admin"]
    notes: str
```

---

## 4. Stage 2 — Memory & Retrieval

### Two-tier memory

| Tier        | Store              | TTL        | Contents                                                         |
|-------------|--------------------|-----------:|------------------------------------------------------------------|
| Short-term  | Redis              | 24–72h     | Today's plan, in-flight tasks, recent check-ins, negotiation log |
| Long-term   | Pinecone + Postgres| permanent  | Habit embeddings, completion history, reflections, goal trajectory |

### Memory Agent API (called by Planner & Reflection)
- `get_today_context() -> TodayContext` — Redis.
- `query_past_performance(goal_id, k=10) -> list[PerfRecord]` — Pinecone hybrid search, filtered by `goal_id` + date range.
- `get_behavior_patterns(context) -> list[Pattern]` — Pinecone semantic match + Postgres aggregate (e.g., "workouts after 20:00 → 0/8 completion").
- `upsert_reflection(day_summary)` — called by nightly job.

### Metadata schema (Pinecone)
```
{
  "user_id": str,
  "goal_id": str | null,
  "kind": "completion" | "reflection" | "habit",
  "time_bucket": "morning" | "afternoon" | "evening" | "night",
  "completed": bool,
  "date": "YYYY-MM-DD"
}
```
Filter-first retrieval is critical — semantic alone is noisy on behavioural data.

---

## 5. Stage 3 — Plan + Negotiate (LangGraph core)

### Graph

```
         ┌──────────┐
         │ planner  │──┐
         └──────────┘  │
              │        │ (revision edge)
              ▼        │
         ┌──────────┐  │
         │constraint│──┘
         └──────────┘
              │
              ▼
         ┌──────────┐        ┌───────────────────────────┐
         │reflection│───────▶│ Memory.get_behavior_patterns │
         └──────────┘        └───────────────────────────┘
              │
              ▼
         ┌──────────┐
         │negotiator│ ── decides: accept | revise | escalate
         └──────────┘
         /    |    \
     accept revise  escalate → user approval
```

### Shared state (TypedDict)

```python
class PlanState(TypedDict):
    goals: list[Goal]
    constraints: list[Constraint]
    draft_plan: list[Block]       # planner output
    violations: list[Violation]   # constraint output
    reflections: list[Insight]    # reflection output
    negotiation_history: list[Turn]
    iteration: int
    final_plan: Plan | None
    escalation: EscalationReason | None
```

### Loop control
- **Max 4 iterations**, then escalate to user.
- **Convergence**: no new violations AND no new reflection insights for one full turn.
- Every turn appended to `negotiation_history` — this log powers the demo UI (the "watch agents argue" moment).

### Agent contracts — one role each, no overlap

| Agent        | May do                                        | Must NOT do                      |
|--------------|-----------------------------------------------|----------------------------------|
| Planner      | propose blocks, optimize for goals            | reason about feasibility         |
| Constraint   | flag violations with severity                 | propose alternatives             |
| Reflection   | surface historical evidence                   | judge or decide                  |
| Negotiator   | synthesize, pick winner per conflict, emit revision directive | invent new blocks |

Cross-concern leakage is the #1 failure mode — enforced via Pydantic output schemas.

### Example turn (from shortlist doc)
```
Planner:     "Schedule workout at 22:00"
Constraint:  "Violates sleep minimum 7h → sleep score −23%"
Reflection:  "User skipped 8/8 workouts scheduled after 20:00"
Negotiator:  "Shift to 07:00 — historical completion 71%"
Resolution:  Plan updated, trade-off logged to long-term memory
```

---

## 6. Stage 4 — Execution

1. `final_plan` → Execution Agent materialises `Task` rows in Postgres.
2. Scheduler (APScheduler v1, Celery Beat later) emits notification jobs at block start.
3. Delivery via FCM / webhook / email (pluggable `Notifier` interface).
4. Completion signals: `POST /complete/{task_id}` → Redis `today.completions` + Postgres.
5. End-of-day cron (23:00 local) triggers Stage 5.

---

## 7. Stage 5 — Reflection & Memory Update (nightly)

LangGraph subgraph, runs once per user per day:

1. Diff `final_plan` vs `today.completions` → completion matrix.
2. Reflection Agent embeds `(context → outcome)` pairs.
3. Pattern detection over moving windows (7d / 30d / 90d):
   - time-of-day × goal-kind × completion rate
   - streak detection, regression detection
4. Upsert embeddings to Pinecone with the metadata schema above.
5. Write natural-language insights to Postgres `insights` table (consumed by Planner RAG).
6. Garbage collection:
   - prune Redis `today.*`
   - compact Pinecone vectors older than 90d into summary vectors

---

## 8. Tech Stack

| Layer                | Choice                                  | Rationale                                   |
|----------------------|-----------------------------------------|---------------------------------------------|
| Orchestration        | LangGraph                               | stateful negotiation loop                   |
| Agent framework      | LangChain + Pydantic v2 outputs         | structured, testable                        |
| Planner LLM (paid)   | GPT-4o (OpenAI)                         | only paid agent; quality matters here       |
| Negotiator LLM (free)| Llama 3.3 70B Versatile via Groq        | different family from Planner → no collusion|
| Reflection LLM (free)| Gemini 2.5 Flash (Google AI Studio)     | RAG synthesis on free tier                  |
| Constraint / Execution (free) | Llama 3.1 8B Instant via Groq  | fast JSON / rule-check                      |
| Nightly Reflection (free) | Gemini 2.5 Flash (batched)         | once/day, fits free-tier daily quota        |
| Embeddings           | `text-embedding-3-small`                | cheap, good enough for behavioural data     |
| Vector DB            | Pinecone serverless                     | metadata filtering is non-negotiable here   |
| Cache / short-term   | Redis (streams + TTL)                   | event bus + today-state                     |
| SQL                  | Postgres (Supabase acceptable)          | source of truth                             |
| API                  | FastAPI                                 | Pydantic-native                             |
| Scheduler            | APScheduler → Celery + Beat             | simple dev, scalable prod                   |
| Notifications        | FCM / ntfy.sh / email (pluggable)       |                                             |
| Observability        | LangFuse (agent traces) + OpenTelemetry | trace every negotiation turn                |
| Container            | Docker Compose (dev) → k8s + Helm (prod)|                                             |
| CI                   | GitHub Actions: lint + pytest + eval    |                                             |

---

## 9. Agent Responsibility Matrix

| Agent           | Reads                                    | Writes                                 | LLM                              | Tier |
|-----------------|------------------------------------------|----------------------------------------|----------------------------------|------|
| Memory          | Redis, Pinecone, Postgres                | Redis, Pinecone, Postgres              | none                             | —    |
| Planner         | Memory, goals, calendar                  | `draft_plan`                           | GPT-4o (OpenAI)                  | Paid |
| Constraint      | `draft_plan`, constraints                | `violations`                           | Llama 3.1 8B Instant (Groq)      | Free |
| Reflection      | Memory patterns, `draft_plan`            | `reflections`                          | Gemini 2.5 Flash (Google AI Studio) | Free |
| Negotiator      | full `PlanState`                         | revision directive or `final_plan`     | Llama 3.3 70B Versatile (Groq)   | Free |
| Execution       | `final_plan`                             | Postgres tasks, notifications          | Llama 3.1 8B Instant (Groq)      | Free |
| Reflection Job  | day's plan + completions                 | long-term memory, insights table       | Gemini 2.5 Flash (batched)       | Free |

**Provider diversity**: OpenAI + Groq + Google → three families; Negotiator (Llama) is guaranteed-different from Planner (GPT-4o), which is what keeps the negotiation honest.

**Free-tier headroom (solo user)**:
- Groq: 30 RPM / 14.4k RPD per model — solo use ≤ 12 calls/day → ~1000× headroom.
- Gemini 2.5 Flash: 10 RPM / 250 RPD — solo use ≤ 2 calls/day → ~125× headroom.

**Monthly cost (solo)**: ~$2–4/mo (GPT-4o Planner only); everything else $0.

---

## 10. Data Flow (sequence, one planning cycle)

```
User ──POST /plan/today──▶ FastAPI
FastAPI ──build PlanState──▶ Memory.get_today_context + goals/constraints
Memory ───────────────────▶ PlanState seeded
LangGraph: planner → constraint → reflection → negotiator
  (loop up to 4x)
negotiator.accept ─────────▶ final_plan
Execution ────────────────▶ Postgres tasks + schedule notifications
Response ─────────────────▶ final_plan + negotiation_history to UI
23:00 cron ───────────────▶ Reflection job → long-term memory updated
```

---

## 11. API Surface (v1)

| Method | Path                      | Purpose                                |
|--------|---------------------------|----------------------------------------|
| POST   | /goals                    | create/update goal                     |
| POST   | /constraints              | create/update constraint               |
| POST   | /calendar/sync            | pull calendar events                   |
| POST   | /checkin                  | daily check-in (mood, energy)          |
| POST   | /plan/today               | run planning cycle, return plan + log  |
| POST   | /complete/{task_id}       | mark task complete                     |
| GET    | /plan/today               | fetch current plan                     |
| GET    | /negotiation/{plan_id}    | fetch full negotiation transcript      |
| GET    | /insights                 | recent behavioural insights            |

---

## 12. Evaluation Harness

Mandatory — this also ticks the "Model monitoring & eval" skill box.

- **Golden-day fixtures**: 20 hand-crafted `(goals, calendar, constraints, history)` tuples with **property assertions**, not exact plans:
  - sleep ≥ 7h
  - no workout block after 20:00 given history pattern X
  - at least one deep-work block ≥ 90 min
  - total planned minutes ≤ waking window
- **Regression gate**: assertion pass rate on every PR via GitHub Actions.
- **Trace review**: LangFuse links attached to failing cases.
- **Online metrics**: plan acceptance rate, completion rate, avg negotiation iterations, escalation rate.

---

## 13. Observability

- Every agent call logged to LangFuse with `plan_id`, `iteration`, `agent`, `input_state_hash`, `output`.
- OpenTelemetry spans: ingest → memory → each graph node → execution.
- Dashboards: negotiation iteration histogram, escalation rate, completion-vs-plan drift.

---

## 14. Deployment Topology

### Dev
- Single Docker Compose file: `api`, `worker`, `postgres`, `redis`, `pinecone-proxy` (or cloud).

### Prod
- Kubernetes (Helm chart).
- Deployments: `api` (FastAPI), `scheduler` (APScheduler/Celery Beat), `worker` (Celery), `reflection-cron` (k8s CronJob).
- Horizontal scale on `api` and `worker`; scheduler is singleton (leader election).
- Secrets via k8s Secret + External Secrets Operator.

---

## 15. Build Order (4–6 weeks)

> Weeks below are the **backend track**. `ux_plan.md §14` runs a **parallel frontend track** on the same weeks (Onboarding in Week 1, Today screen in Week 2, etc.). The two tracks integrate weekly at sprint boundaries — neither is behind the other.

| Week | Deliverable |
|------|-------------|
| 1    | Schemas, Postgres, FastAPI skeleton, Redis, Pinecone, Memory Agent read/write |
| 2    | Planner + Constraint agents, single-shot plan (no loop) |
| 3    | LangGraph negotiation loop + Reflection agent + history retrieval |
| 4    | Execution agent, scheduler, notifications, nightly reflection job |
| 5    | LangFuse, eval harness, Docker, deployment |
| 6    | Demo UI (Streamlit or Next.js) to visualize the agent debate — portfolio money shot |

---

## 16. Portfolio Differentiators

- **Visible negotiation transcript** in the demo UI — recruiters watch agents actually disagree.
- **Constraint Agent framed as structural Responsible-AI guardrail**, not just validation.
- **Multi-provider agent diversity** (OpenAI GPT-4o planner vs Groq Llama 3.3 70B negotiator vs Gemini 2.5 Flash reflection) prevents single-model collusion — a defensible design choice worth a README section.
- **Two-tier memory with filter-first retrieval** — most RAG demos stop at semantic search; this one shows metadata-driven behavioural retrieval.

---

## 17. Risks & Mitigations

| Risk                                             | Mitigation                                               |
|--------------------------------------------------|----------------------------------------------------------|
| Agents collapse into one (role leakage)          | Pydantic output schemas per agent; eval asserts separation |
| Negotiation never converges                      | 4-iteration cap → escalate to user                       |
| Pinecone noise on behavioural retrieval          | metadata filters required on every query                 |
| LLM cost explosion                               | cache memory retrievals; GPT-4o-mini for execution agent |
| Cold-start: no history for Reflection            | bootstrap with heuristic patterns; degrade gracefully    |
| Scheduler drift / missed notifications          | idempotent job keys + monitoring on delivery latency     |

---

*Source: derived from `docs/research/shortlisted_projects.md` (P2 — Autonomous Life Ops System). Last updated: 2026-04-24.*
