# ARO Web

Mobile-first Next.js 15 frontend for the ARO multi-agent backend.

## Quick start

```bash
cd web
cp .env.example .env.local      # fill in NEXT_PUBLIC_DEV_USER_ID at minimum
npm install
npm run dev                     # http://localhost:3000
```

The Next dev server proxies `/api/v1/*` to the FastAPI backend on
`http://localhost:8000` (see `next.config.ts`). Start the backend in a
separate shell — see project root README.

## Demo path (5 minutes)

1. **Onboarding** — `/onboarding`. Pick 2-3 domains → choose difficulty
   per domain → fill realities (wake time, work hours, fixed commitments)
   → past behaviour → preview plan → Accept.
2. **Today** — lands on `/today`. Look at the *Decisions* section first
   (every entry has a `Reason:` line). Tap **Done** on a block, then
   **Modify** on another → reason chips → "Show options" → accept an
   alternative.
3. **Reflect** — bottom-of-screen link → emoji scales for energy + mood
   → branching reasons for skipped/partial blocks → submit. The
   **Insight card** swaps in immediately.
4. **Insights** — `/insights`. Latest insight up top, then patterns
   (filterable by domain, with cold-start copy if there isn't enough
   data), then paginated history.
5. **Weekly** — `/weekly`. Adherence + per-domain trends, the *What
   cost you the most* panel (penalty bars + top violations), key
   patterns, and the strategy picker. Locking in a strategy POSTs to
   `/weekly/strategy` and feeds next week's planner.
6. **Debates** — `/debates`. Last 14 days of plans listed with iter +
   turn counts. Tap a row to read the agent transcript.
7. **Settings** — `/settings`. Profile/difficulty/pause, goals,
   constraints, calendar, metrics, push notifications, rules (with
   progressive-disclosure groups + search + reset-per-domain).

## Environment variables

| Var | Where | Purpose |
|---|---|---|
| `NEXT_PUBLIC_API_BASE` | browser | API base path (default `/api/v1`). Override only when bypassing the rewrite. |
| `API_PROXY_TARGET` | server | Origin the `/api/v1/*` rewrite forwards to. Defaults to `http://localhost:8000` for dev. |
| `NEXT_PUBLIC_DEV_USER_ID` | browser | Sent as `X-User-Id` when localStorage doesn't have one. MVP-only. |
| `NEXT_PUBLIC_VAPID_PUBLIC_KEY` | browser | URL-safe base64 VAPID public key for web push. |

Lift `X-User-Id` to JWT before any public deploy — see `api_contract.md §0`.

## Vercel deploy

Project root: `web/` (set in Vercel project settings if importing the
monorepo). Required env vars:

- `API_PROXY_TARGET` → public URL of the deployed FastAPI backend
- `NEXT_PUBLIC_VAPID_PUBLIC_KEY` → matches the backend's VAPID private key

`vercel.json` already sets the right caching headers for `/sw.js` and
the manifest. The `/api/v1/*` rewrite reads `API_PROXY_TARGET` from the
Vercel runtime env at request time.

## Architecture

- App Router; mobile shell `max-w-md` flex column with bottom nav (5
  tabs: Today / Insights / Weekly / Debates / Settings — hidden during
  onboarding).
- `lib/api.ts` — typed `fetch` wrapper with RFC 7807 error decoding.
  All endpoints flow through `lib/endpoints.ts`.
- `lib/types.ts` — hand-written from `docs/architecture/api_contract.md`.
- `components/ui/*` — small primitives (`Button`, `Card`, `Pill`,
  `ReasonLine`, `Sheet`, `Empty`, `ErrorBanner`).
- `public/sw.js` + `lib/push.ts` — web push registration + subscribe
  flow; backend sends.

## Quality gates

```bash
npm run typecheck   # tsc --noEmit
npm run lint        # next lint
npm run build       # production build
```
