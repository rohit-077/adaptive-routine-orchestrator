# Adaptive Routine Orchestrator (ARO) — UX Plan (User's Perspective)

> The single source of truth for what a user sees, taps, and feels.
> Paired with `aro_pipeline.md` (the system architecture).
> Guiding principle: **agents are invisible but felt** — the user never reads the word "agent" inside the app.

---

## 0. UX Principles (decide once, enforce everywhere)

1. **Transparency over magic** — every scheduling decision is tappable to see *why*. No black-box planning.
2. **Constraints over aspirations** — onboarding asks what's real, not what's ideal.
3. **Decisions before tasks** — the daily screen leads with *what changed and why*, then the action list.
4. **The debate is visible, not hidden** — but secondary. Primary UX stays calm; the negotiation lives in its own tab.
5. **Low-friction logging** — 1-tap Done/Skip/Partial. Reflection ≤ 60 seconds.
6. **Negotiation, not control** — the system proposes, the user overrides. Always leave a free-text escape hatch.
7. **Reward loop closes same-session** — every reflection ends with an instant insight.

---

## 1. First-Time Experience (Onboarding, 5 screens)

### Screen 1 — "What do you want to improve?"
User selects from:
- Fitness
- Diet
- Learning
- Sleep
- Career
- Mental & Recovery

**Rules**
- Cap at **4–5 selections** (raised from 3–4 with the addition of Mental — Sleep + Mental are foundational and often coexist)
- If user picks >4: subtle warning *"Each domain you add becomes harder to sustain"*
- Each selected domain expands to a one-line follow-up: *"Fitness → what's the goal?"* (free text, optional)
- Nothing is mandatory — user can skip any domain, including Sleep

### Screen 1.5 — "How strict should we be?" (Difficulty)

For each selected domain, user picks one: **Easy / Medium / Hard**.

```
Sleep         [ Easy ]  [•Medium]  [ Hard ]
Fitness       [•Easy ]  [ Medium]  [ Hard ]
Mental        [ Easy ]  [•Medium]  [ Hard ]
```

Inline copy under the selector (one line each):
- **Easy** — "We'll forgive misses. Penalties softened ×0.7."
- **Medium** — "Default. You picked the goal; we'll hold you to it."
- **Hard** — "Strict. Penalties amplified ×1.5. Pick this if you want the system to push back."

Defaults to Medium for every selected domain. User can change later in Settings — the change is logged and surfaced in the next Weekly Review. See `scoring_system.md §2`.

> **Why this screen matters**: this is the single biggest user-facing lever. Without it, every user gets the same strictness. With it, the orchestrator personalises without retraining.

### Screen 2 — "Your reality" (Constraints)

Ask for what's actually fixed:
- Wake-up time
- Work / study hours
- Preferred workout time (optional)
- Budget constraint (optional)
- Fixed weekly commitments (day + time block, repeatable)

Framed explicitly as "constraints, not aspirations" — this is what makes the app feel different from a habit tracker.

### Screen 3 — "Past behavior"

Three short prompts — this is what feeds the Reflection Agent on day 1 (solves cold-start):
- *"What usually breaks your routine?"*
- *"When do you feel most productive?"*
- *"What have you tried before?"*

Each is free text or multi-select chips. Skippable but discouraged.

### Screen 4 — "Plan Preview" (important — do not skip)

Do **not** instantly lock a plan. Show:

```
Here's your initial plan:
  • Workout:  7 PM
  • Study:    9–10 PM
  • Sleep:    12 AM

⚠ Potential risk: Late workout may affect consistency.
```

Actions: **[ Accept ]** · **[ Adjust ]**

This screen is the first time the user sees the system *think*. It sets the expectation for every future morning.

---

## 2. Daily Morning — "Today's Plan"

The core screen. Three stacked sections.

### Section A — Decisions (NOT tasks)

Leads the screen. Shows what the system changed overnight and why:

```
We adjusted your plan today:

 • Workout moved to 11 AM
   Reason: You skipped 3 late workouts last week

 • Study reduced to 1.5 hrs
   Reason: Burnout pattern detected
```

On first-ever day (no history): this section is replaced with *"Here's your starting plan — we'll learn what works for you."*

### Section B — Action Plan

Simple list of today's blocks:

```
 ☐ Workout (11 AM)
 ☐ Study  (2–3:30 PM)
 ☐ Sleep by 11:30 PM
```

Each row has three quick actions: **Accept · Modify · Skip**

### Section C — Flexibility (Negotiation UX)

Tapping **Modify** on a row opens system-proposed alternatives — this is the Negotiator speaking, in user language:

```
Can't do 11 AM workout?

Options:
  • 6 PM       (moderate risk — history suggests you'll skip)
  • Skip today (low impact — goal still on track)
  • Something else…   ← free-text override
```

"Something else…" is the escape hatch. Free text re-runs negotiation with the user's note as a constraint.

---

## 3. During the Day (Low-Friction)

### Smart Nudges (contextual, not spammy)

Tone examples:
- *"You're 1 hour away from workout time."*
- *"You usually skip at this hour — stay consistent."* (only after history exists)

Week-1 users with no history: fall back to neutral time-based reminders. No predictive copy until the pattern is real.

### 1-Tap Logging

From notification or app:
- ✅ Done
- ❌ Skipped
- ⚠ Partial

That's it. No forms during the day. Reasons come at reflection time.

---

## 4. End-of-Day Reflection (most important)

Kept ≤ 60 seconds. This is where the system becomes powerful — bad UX here kills the whole feedback loop.

### Dynamic questions (adaptive, not generic)

Start with emoji scales for energy + mood (one tap each):
```
Energy:  😴  🙂  ⚡  🔥
Mood:    😣  😐  🙂  😄
```

Then **branching questions based on today's outcomes**:

```
You skipped your workout.

What was the reason?
  • No time
  • Low energy
  • Not motivated
```

### Follow-up (adaptive)

If user selects "Low energy":

```
What caused low energy?
  • Poor sleep
  • Heavy meals
  • Work fatigue
```

Feels like a conversation, but is fully structured data underneath.

### Optional Free Input

*"Anything else affecting your day?"* — single text field. Skippable.

---

## 5. Instant Insight (Reward Loop)

Immediately after reflection submits, show one card:

```
Insight:
  You tend to skip workouts after 8 PM
  → Suggestion: Avoid late scheduling
```

Rules: **short, sharp, actionable**. One insight max. If no new pattern detected, show a streak/consistency stat instead — never show nothing.

---

## 6. Next-Day Adaptation (the Magic Moment)

The next morning's Decisions section makes the insight real:

```
We updated your plan:
  • Workout moved to morning
  • Study split into shorter sessions

Reason: Based on your energy patterns from this week
```

This is where the user thinks *"this system understands me"*. It only works if steps 4 → 5 → 6 stay tightly coupled.

---

## 7. Weekly Review

Auto-generated, Sunday evening. Not a task — a screen that opens on tap.

### Metrics
- Plan adherence: 68%
- Workout consistency: ↑ 20%
- Study time: ↓ (burnout detected)

### Key Patterns
```
 • You perform best in morning hours
 • You skip tasks on Sundays
```

### Strategy adjustment (feeds the Planner directly)

```
Next week strategy?
  • Push harder
  • Stay consistent
  • Reduce load
```

Selection becomes a prior on next week's planning cycles.

---

## 8. Invisible Multi-Agent UX (felt, not named)

The user never sees the word "agent". What they feel:

1. **Conflict resolution** — *"Workout vs Study clash → system asks for priority"*
2. **Memory awareness** — *"You've skipped 3 similar tasks before"*
3. **Predictive adjustments** — *"Scheduling earlier to avoid failure"*

---

## 9. Debates Tab (secondary — for curiosity + portfolio demo)

Hidden behind a bottom-tab, not surfaced in the main flow. Lists every negotiation transcript in reverse chronological order. Tap a day → see the full debate:

```
🧠 Planner:    "Workout at 22:00 — only free window I found."
🛡 Constraint: "Breaks sleep minimum by 1h 30m. Sleep score −23%."
🔍 Reflection: "You've skipped 8/8 workouts scheduled after 20:00."
⚖ Negotiator:  "Move workout to 07:00. Historical completion 71%."
✅ Resolved.
```

**Why this tab exists**: recruiters watching the portfolio demo need to see the multi-agent debate explicitly. Casual users will never open it — that's fine.

---

## 10. Navigation (bottom tabs)

| Tab | Purpose |
|---|---|
| **Today** | Decisions + Action Plan + in-progress state |
| **Insights** | Behavioural patterns learned over time |
| **Weekly** | Metrics, patterns, strategy picker |
| **Debates** | Negotiation archive (secondary; portfolio demo) |
| **Settings** | Domains, difficulty, rule toggles, constraints, calendar, notifications, pause |

### 10.1 Settings — Rule toggles UX (progressive disclosure)

The full rule catalogue is ~50 rules across 6 domains × 3 tiers. A flat list of 50 toggles is unusable. Required behaviour:

- **Collapsed by default**, grouped by domain; each domain header shows `(N enabled / M total)`.
- **Hard rules are visible but not toggleable** — render with a lock icon and a tooltip *"Required by template — change difficulty to soften."*
- **Soft + preferences only** are toggleable. Default-on for both.
- **Search bar** at the top filters by rule text or rationale.
- **"Reset to defaults"** per domain.
- Disabling a rule prompts an optional one-line reason (stored on `user_rule_overrides.reason`).

### 10.2 Settings — Pause

Pause section near the bottom: `Pause until [date picker]` + a copy line *"Scoring suspended. Streaks freeze. Pushes off."*. Shows a banner on the Today screen while active.

---

## 11. Common UX Mistakes to Avoid

| Mistake | Rule |
|---|---|
| Too many inputs | Every screen = one decision. Cap onboarding at 5 screens (1, 1.5, 2, 3, 4). |
| Generic feedback | Every insight must cite specific user data. No "good job!" filler. |
| Over-controlling system | Always leave a free-text override on Modify. Never force a choice. |
| Hiding the why | Every scheduling decision has a "Reason: …" line. Non-negotiable. |
| Reflection as a form | It's a conversation. Branching > long forms. |

---

## 12. Final Flow (one-line summary)

```
Onboarding → Plan Preview → Daily Plan (Decisions + Actions)
    → Tracking → Reflection → Instant Insight → Next-Day Adaptation
    → Weekly Strategy → (loop)
```

---

## 13. Minimum Demo Path (for the 3-min portfolio video)

1. Open app → Today's Plan already generated.
2. Show the **Decisions** section — *"We moved your workout because…"*
3. Tap **Modify** on a block → show system-proposed alternatives (Negotiator speaking).
4. Open **Debates** tab → scroll one transcript showing agents disagreeing.
5. Show an **Insight card** from yesterday's reflection.
6. Cut to next morning → show the adaptation land in Decisions.

Total: ~90 s demo + 90 s narration = 3-min video.

---

## 14. Build Order (UX track, parallel to backend build)

| Week | UX deliverable |
|---|---|
| 1 | Onboarding (5 screens incl. Difficulty) + hardcoded Plan Preview |
| 2 | Today screen — Decisions + Action Plan + Accept/Modify/Skip |
| 3 | Reflection flow (adaptive branching) + Instant Insight card |
| 4 | Notifications + 1-tap logging during the day |
| 5 | Weekly Review + Debates archive |
| 6 | Polish pass + recording the demo video |

**Frontend stack**: Next.js + Tailwind + shadcn/ui. Fast to build, clean on video, easy to deploy on Vercel free tier.

---

## 15. Open Decisions (to lock before building)

1. **Web-first or mobile-first?** — Recommend web-first (Next.js PWA). Faster to build, recruiters open it on desktop. Mobile is v2.
2. **Notification channel v1** — email or browser push? Recommend browser push (free, instant, demo-friendly).
3. **Auth** — magic link (Supabase Auth) or skip entirely for the demo (single-user localhost)? Recommend skip for MVP, add Supabase Auth before public demo.

---

*Source of truth for user-facing experience. Pair with `aro_pipeline.md` for architecture. Last updated: 2026-04-29.*
