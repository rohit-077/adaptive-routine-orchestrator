# Adaptive Routine Orchestrator (ARO) — Project Setup

> Repo layout, hosting choices, and environment template. Paired with `aro_pipeline.md`, `api_contract.md`.
> Lock these before writing code.

---

## 1. Repo Structure

**Decision: single monorepo.** Rationale: solo dev, shared types between `api` (Pydantic) and `web` (generated from OpenAPI), one deploy pipeline, one commit history for the portfolio demo.

```
aro/
├── README.md                     # portfolio-facing; demo video + architecture links
├── .env.example                  # template, committed
├── .gitignore
├── docs/
│   ├── architecture/             # current docs live here
│   └── research/
├── api/                          # FastAPI backend
│   ├── main.py                   # app factory, router mounting
│   ├── config.py                 # pydantic-settings, reads .env
│   ├── schemas.py                # Pydantic v2 models (mirrors data_model.md)
│   ├── db/
│   │   ├── base.py               # SQLAlchemy Base
│   │   ├── models.py             # ORM tables
│   │   └── session.py
│   ├── alembic/                  # migrations
│   ├── domains/                  # YAML domain templates (fitness.yaml, …)
│   ├── prompts/                  # agent prompts (planner.md, …) with frontmatter
│   ├── agents/
│   │   ├── planner.py
│   │   ├── constraint.py
│   │   ├── reflection.py
│   │   ├── negotiator.py
│   │   └── execution.py
│   ├── graph/
│   │   └── negotiation.py        # LangGraph state machine
│   ├── services/
│   │   ├── memory.py             # Redis + Pinecone facades
│   │   ├── calendar.py
│   │   ├── push.py               # VAPID send
│   │   └── scheduler.py          # APScheduler jobs (nightly replan, nudges)
│   ├── routers/
│   │   ├── onboarding.py
│   │   ├── plans.py
│   │   ├── tasks.py
│   │   ├── checkins.py
│   │   ├── weekly.py
│   │   └── push.py
│   ├── seed.py                   # seed patterns → Pinecone at boot
│   ├── evals/                    # pytest fixtures per agent
│   └── tests/
├── web/                          # Next.js PWA
│   ├── app/                      # App Router
│   │   ├── onboarding/
│   │   ├── today/
│   │   ├── reflect/
│   │   ├── insights/
│   │   ├── weekly/
│   │   ├── debates/
│   │   └── settings/
│   ├── components/               # shadcn/ui-based
│   ├── lib/
│   │   ├── api.ts                # typed client (from OpenAPI)
│   │   └── push.ts               # SW registration, VAPID
│   ├── public/
│   │   └── sw.js                 # service worker
│   ├── styles/
│   └── package.json
├── scripts/
│   ├── gen-openapi.sh            # dump api OpenAPI → web/lib
│   └── seed-pinecone.py
├── docker-compose.yml            # postgres + redis for local dev
└── pyproject.toml                # uv-managed api deps
```

**Rules**
- `api/` and `web/` are independently deployable; monorepo is for ergonomics, not coupling.
- Web consumes the API over HTTP only — no shared imports.
- Types flow one way: Pydantic → OpenAPI → TS client. Never hand-write `web/lib/api.ts` types.

---

## 2. Hosting

**Decision locked:**

| Component | Host | Tier | Cost |
|---|---|---|---|
| API (FastAPI) | **Fly.io** | shared-cpu-1x, 256 MB, 1 machine, auto-stop | ~$2/mo |
| Web (Next.js) | **Vercel** | Hobby | Free |
| Postgres | **Supabase** | Free tier (500 MB, 50k MAU) | Free |
| Redis | **Upstash** | Free tier (10k cmd/day, 256 MB) | Free |
| Pinecone | **Pinecone Serverless** | Free ($0 under ~$15 usage) | Free |
| LangFuse | **LangFuse Cloud** | Hobby | Free |
| Push | VAPID self-signed | — | Free |

**Total**: ~$2/mo infra + ~$2-4/mo GPT-4o (Planner only) ≈ **$4-6/mo all-in**.

**Why these**:
- Fly.io: persistent filesystem not needed; auto-stop keeps cost floor near zero when idle. Alternative considered: Render free tier — rejected because the free plan spins down aggressively and cold starts break scheduler jobs.
- Supabase: managed Postgres with pooler + easy migration path to their Auth when we add login.
- Upstash Redis: HTTP + native Redis protocol, generous free tier, works from Fly.io.
- Pinecone Serverless: keeps portfolio value ("uses real vector DB"); pgvector is the fallback if costs change.

**Deploy paths**:
- `api`: `fly deploy` from `api/` (Dockerfile).
- `web`: Vercel GitHub integration, auto-deploy on `main`.
- Secrets: `fly secrets set …` for API; Vercel project env for web.

---

## 3. `.env.example`

Commit this file. Never commit real `.env`.

```bash
# ── Core ─────────────────────────────────────────────
APP_ENV=dev                        # dev | staging | prod
APP_BASE_URL=http://localhost:8000
WEB_BASE_URL=http://localhost:3000
LOG_LEVEL=INFO

# ── Auth (MVP: no auth; dev uses header) ─────────────
DEV_USER_ID=00000000-0000-0000-0000-000000000001
# SUPABASE_JWT_SECRET=                # add when auth lands

# ── Postgres (Supabase) ──────────────────────────────
DATABASE_URL=postgresql+psycopg://user:pass@host:5432/aro
DATABASE_POOL_SIZE=5

# ── Redis (Upstash) ──────────────────────────────────
REDIS_URL=rediss://default:pass@host:6379
REDIS_KEY_PREFIX=aro:

# ── Pinecone ─────────────────────────────────────────
PINECONE_API_KEY=
PINECONE_INDEX=aro
PINECONE_ENV=us-east-1-aws
PINECONE_DIM=1536

# ── LLM providers ────────────────────────────────────
OPENAI_API_KEY=                    # Planner (GPT-4o)
GROQ_API_KEY=                      # Negotiator, Constraint, Execution
GOOGLE_API_KEY=                    # Reflection (Gemini 2.5 Flash)

# ── Embeddings ───────────────────────────────────────
EMBEDDING_PROVIDER=openai          # openai | voyage
EMBEDDING_MODEL=text-embedding-3-small

# ── Observability ────────────────────────────────────
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=https://cloud.langfuse.com

# ── Push (VAPID) ─────────────────────────────────────
VAPID_PUBLIC_KEY=
VAPID_PRIVATE_KEY=
VAPID_SUBJECT=mailto:you@example.com

# ── Scheduler ────────────────────────────────────────
NIGHTLY_REPLAN_CRON="0 3 * * *"    # 03:00 user-local; per-user tz in code
REFLECTION_SYNTHESIS_CRON="0 4 * * *"

# ── Feature flags ────────────────────────────────────
FEATURE_WEEKLY_REVIEW=true
FEATURE_DEBATES_TAB=true
```

**Loading**: `api/config.py` uses `pydantic-settings` — missing required vars fail at boot. `APP_ENV=dev` disables auth middleware and allows `X-User-Id` header.

---

## 4. Local Dev

```bash
# one-time
cp .env.example .env                          # fill secrets
docker compose up -d                          # postgres + redis
uv sync                                       # api deps
cd api && alembic upgrade head && python seed.py
cd ../web && pnpm install

# run
cd api && uv run uvicorn main:app --reload    # :8000
cd web && pnpm dev                            # :3000
```

`docker-compose.yml` covers Postgres + Redis only. Pinecone + LLMs use real cloud endpoints (free tiers) — no local mocks.

---

## 5. CI

Single GitHub Actions workflow:

| Stage | What | Blocking? |
|---|---|---|
| `lint` | ruff + mypy (api), eslint + tsc (web) | yes |
| `test` | pytest (api), playwright smoke (web) | yes |
| `evals` | pytest `api/evals/` — agent fixtures | yes |
| `openapi-check` | regenerate TS client, fail if diff | yes |
| `deploy-api` | fly deploy on `main` | only on main |
| `deploy-web` | handled by Vercel integration | — |

---

## 6. Open items (non-blocking)

- **Supabase Auth**: deferred to post-demo. Route guard already accounts for it.
- **Google Calendar ingest**: v2. For MVP, manual event entry via `/calendar/events`.
- **Mobile**: PWA install only. Native app post-portfolio.

---

*Source: consolidates hosting + env decisions. Last updated: 2026-04-24.*
