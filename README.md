# ARO — Adaptive Routine Orchestrator

> A multi-agent AI planner that learns your rhythms, designs your day, and adapts when life happens.

<p align="center">
  <img src="screenshots/landing-desktop-full.png" alt="ARO landing page" width="720"/>
</p>

ARO is a full-stack AI application that turns five specialized LLM agents into a daily routine planner. The agents **negotiate** a schedule that respects your real constraints (work hours, commitments, energy patterns) and learns from how you actually live — not how you *intend* to.

Built as an exploration of **agentic AI systems**: multi-agent negotiation, RAG over behavioural patterns, structured LLM outputs, and a production-grade Python/TypeScript stack.

---

## Table of contents

- [What makes it interesting](#what-makes-it-interesting)
- [Architecture](#architecture)
- [The five agents](#the-five-agents)
- [Tech stack](#tech-stack)
- [Screenshots](#screenshots)
- [Local setup](#local-setup)
- [Project structure](#project-structure)
- [Documentation](#documentation)

---

## What makes it interesting

| Capability | How it's done |
|---|---|
| **Multi-agent negotiation** | LangGraph state machine routes proposals between Planner ↔ Constraint ↔ Negotiator until a feasible plan converges (or escalates). |
| **Pattern memory (RAG)** | Reflection agent mines behavioural patterns (e.g. *"user skips workouts after 9pm"*) into Pinecone embeddings; future plans retrieve relevant patterns as context. |
| **Domain-aware planning** | Onboarding adapts to the goals you select (fitness, sleep, learning, career, diet, mental). The planner gates block types by domain so a "sleep-only" user never sees workouts. |
| **Soft + hard constraints** | Hard rules (sleep window, commitments) are enforced deterministically; soft rules (preferences, learned patterns) feed into negotiation. |
| **End-of-day reflection loop** | User scores executed blocks; reflection agent updates patterns; tomorrow's plan is generated from today's signal. |
| **Timezone-correct persistence** | Calendar events stored as UTC anchored to user's `ZoneInfo` — no more "6pm hangout at 11:30pm" bugs. |
| **Structured outputs** | Every agent emits typed Pydantic models, not free-form text — making the pipeline testable and debuggable. |

---

## Architecture

```
                      ┌────────────────────┐
                      │   Next.js 15 web   │  ← App Router, React 19, Tailwind
                      └─────────┬──────────┘
                                │  REST (JSON)
                      ┌─────────▼──────────┐
                      │   FastAPI backend  │
                      └─────────┬──────────┘
                                │
        ┌───────────────────────┼────────────────────────┐
        │                       │                        │
┌───────▼───────┐    ┌──────────▼─────────┐    ┌─────────▼────────┐
│  Postgres     │    │  LangGraph         │    │  Pinecone        │
│  (plans,      │    │  negotiation       │    │  (patterns,      │
│  reflections, │    │  state machine     │    │  embeddings)     │
│  calendar)    │    │  ─ 5 LLM agents    │    │                  │
└───────────────┘    └────────────────────┘    └──────────────────┘
                                │
                ┌───────────────┼───────────────┐
                │               │               │
        ┌───────▼─────┐  ┌──────▼──────┐  ┌────▼──────┐
        │ Azure       │  │ Groq        │  │ Azure     │
        │ OpenAI      │  │ Llama 3.3   │  │ embedding │
        │ (GPT-4o)    │  │ 70B / 8B    │  │ -3-small  │
        └─────────────┘  └─────────────┘  └───────────┘
```

Full architectural docs in [`docs/architecture/`](docs/architecture/).

---

## The five agents

| Agent | Model | Role |
|---|---|---|
| **Planner** | Azure GPT-4o | Proposes the initial daily plan from goals, constraints, patterns. |
| **Constraint** | Groq Llama 3.1 8B | Validates hard/soft rules; flags violations. |
| **Negotiator** | Groq Llama 3.3 70B | Resolves conflicts via structured back-and-forth. |
| **Reflection** | Azure GPT-4o-mini | Mines patterns from end-of-day scoring. |
| **Execution** | Groq Llama 3.1 8B | In-day micro-decisions (e.g., user requests a shift). |

Prompts and the LangGraph state diagram: [`docs/architecture/agent_prompts.md`](docs/architecture/agent_prompts.md).

---

## Tech stack

**Backend** — Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy · Alembic · LangGraph · LangChain · Postgres · Redis · Pinecone

**Frontend** — Next.js 15 (App Router) · React 19 · TypeScript · Tailwind CSS · shadcn/ui

**AI providers** — Azure OpenAI (GPT-4o, GPT-4o-mini, text-embedding-3-small) · Groq (Llama 3.3 70B, Llama 3.1 8B)

**Infra** — Docker Compose (local Postgres + Redis) · LangFuse (tracing) · pytest

---

## Screenshots

<p align="center">
  <img src="screenshots/landing-cream-desktop.png" alt="Landing — desktop" width="600"/>
</p>

<p align="center">
  <img src="screenshots/landing-mobile-full.png" alt="Landing — mobile" width="240"/>
  &nbsp;&nbsp;
  <img src="screenshots/phase3-signup.png" alt="Onboarding" width="240"/>
  &nbsp;&nbsp;
  <img src="screenshots/phase2-login.png" alt="Login" width="240"/>
</p>

---

## Local setup

**Prerequisites:** Python 3.12, Node 20+, Docker, an Azure OpenAI deployment, a Groq API key, a Pinecone index.

```bash
# 1. Clone
git clone https://github.com/<you>/adaptive-routine-orchestrator.git
cd adaptive-routine-orchestrator

# 2. Configure secrets
cp .env.example .env            # fill Azure / Groq / Pinecone keys
cp web/.env.example web/.env.local

# 3. Start infrastructure
docker compose up -d            # Postgres + Redis

# 4. Backend
uv sync
cd api
alembic upgrade head
python seed.py
uv run uvicorn main:app --reload    # :8000

# 5. Frontend (new terminal)
cd web
npm install
npm run dev                          # :3000
```

Open `http://localhost:3000` and complete onboarding.

---

## Project structure

```
adaptive-routine-orchestrator/
├── api/                    FastAPI backend
│   ├── agents/             5 LLM agents + LangGraph orchestration
│   ├── routers/            REST endpoints (plans, reflect, onboarding, chat)
│   ├── services/           persistence, embeddings, scoring
│   ├── domains/            domain-specific priors (fitness, sleep, …)
│   ├── prompts/            agent prompt templates
│   ├── graph/              LangGraph state machine
│   ├── scoring/            score-based penalty/reward logic
│   ├── alembic/            DB migrations
│   └── tests/
├── web/                    Next.js 15 frontend
│   ├── app/                App Router pages (today, reflect, onboarding, …)
│   ├── components/         UI components (BlockRow, ModifySheet, …)
│   └── lib/                API client, hooks, formatters
├── docs/architecture/      design docs (pipeline, prompts, data model)
├── scripts/                dev utilities (seed Pinecone, check Azure, …)
└── screenshots/
```

---

## Documentation

| Doc | Contents |
|---|---|
| [`aro_pipeline.md`](docs/architecture/aro_pipeline.md) | End-to-end architecture and request flow |
| [`agent_prompts.md`](docs/architecture/agent_prompts.md) | All agent prompts + LangGraph state machine |
| [`ux_plan.md`](docs/architecture/ux_plan.md) | User experience and screens |
| [`data_model.md`](docs/architecture/data_model.md) | Postgres / Redis / Pinecone schemas |
| [`domain_templates.md`](docs/architecture/domain_templates.md) | 5 domain priors |
| [`scoring_system.md`](docs/architecture/scoring_system.md) | Reflection → pattern → next-day signal |
| [`api_contract.md`](docs/architecture/api_contract.md) | REST routes |

---

## License

[MIT](LICENSE) — free to use, study, and adapt.

---

<p align="center"><sub>Built by Rohit · ARO v1.0</sub></p>
