# Portfolio Projects — Shortlist

> Multi-agent AI projects for portfolio. Evaluated against 21 in-demand skills extracted from live GenAI/Agentic AI JDs (Tiso Studio, CloudAngles, Kore.ai, Infosys, Optum).

---

## Skill Coverage Reference

| Tier | Skills |
|------|--------|
| **Core** | Python, LLMs (GPT/LLaMA/Mistral), RAG, Prompt Engineering, Vector Databases |
| **Frameworks** | LangChain, LangGraph, Multi-agent orchestration, Hugging Face, LlamaIndex |
| **Infra** | FastAPI / REST APIs, Docker / Kubernetes, Model fine-tuning, Model monitoring & eval |
| **Cloud/Data** | Azure OpenAI / AWS / GCP, Embedding models & semantic search, Memory management |
| **Nice-to-have** | PySpark / Databricks, PyTorch / TensorFlow, NLP / Transformer architecture, Responsible AI |

---

## P1 — LearnLoop

**Tagline:** A personal learning OS that finds what you don't know, then teaches it from your own materials.

**Skill score:** 40 / 42 — Rank 1 across all evaluated ideas

**Domains:** Education · Productivity

**Status:** Shortlisted ✅

---

### Core Idea

Two complementary problems merged into one platform:

- **Learning debt tracker (03):** Diagnoses your unknown unknowns through Socratic probing — finds the gaps in what you think you know about a topic.
- **Textbook autopsy (08):** Takes any document (PDF, paper, book) and constructs a full pedagogical learning path from it — concept ordering, prerequisites, quizzes, spaced repetition.

Together they form a complete loop: *find gaps → build resource → teach → track → resurface gaps*.

---

### User Flow

```
User Input
│
├── Topic only          → Web fetch agent (crawls papers, docs, wikis)
├── Partial doc/notes   → Gap filler agent (finds missing prerequisites)
└── Complete doc/PDF    → Doc parser agent (chunks, embeds, indexes)
          │
          ▼
  Resource corpus built
  (chunked, embedded, stored in vector DB)
          │
          ▼
  Knowledge assessment
  (Socratic probe — finds known vs unknown)
          │
          ▼
  Concept map + gap report
  (what you know, what's missing, what's next)
          │
          ▼
  Personalised learning path
  (ordered, prereq-aware, time-estimated)
  User can request modifications before starting
          │
          ▼
  Learn + track loop
  (one question at a time, Socratic sessions, spaced review)
          │
          └── Gaps resurface → back to Assessment
```

---

### Agents

| Agent | Responsibility |
|-------|---------------|
| Web fetch agent | Crawls papers, tutorials, wikis for topic-only input |
| Gap filler agent | Identifies prerequisites missing from partial docs |
| Doc parser agent | Chunks, embeds, and indexes complete documents |
| Knowledge probe agent | Socratic questioning to assess current knowledge state |
| Concept graph builder | Maps dependencies between concepts, detects ordering |
| Prerequisite detector | Identifies what must be learned before what |
| Socratic tutor agent | Delivers one-question-at-a-time teaching sessions |
| Spaced repetition scheduler | Resurfaces weak concepts at optimal intervals |
| Progress tracker agent | Monitors mastery across sessions, triggers gap loop |

---

### Why Multiple Agents Are Necessary

Each agent handles a fundamentally different reasoning task:
- **Fetching** (web agent) ≠ **diagnosing** (probe agent) ≠ **teaching** (tutor agent) ≠ **scheduling** (repetition agent)
- The gap-filler and concept-graph agents must negotiate concept boundaries — one finds missing material, the other determines where it fits in the dependency chain
- A single LLM cannot simultaneously hold the role of assessor, teacher, and tracker without context collapse across long sessions

---

### Tech Stack

| Component | Technology |
|-----------|-----------|
| Orchestration | LangGraph (stateful learning loop graph) |
| Agent framework | LangChain |
| Document ingestion | LlamaIndex + PyPDF / Unstructured |
| Embeddings | OpenAI `text-embedding-3-small` or HuggingFace `all-MiniLM` |
| Vector DB | Pinecone or ChromaDB |
| LLM | GPT-4o / Claude / LLaMA 3 via Hugging Face |
| Fine-tuning | HuggingFace Transformers (domain-specific concept extraction) |
| Backend | FastAPI |
| Deployment | Docker + cloud (AWS / Azure) |
| Monitoring | LangFuse / LangSmith |

---

### Skill Coverage

| Skill | Covered | Notes |
|-------|---------|-------|
| Python | ✅ | All agents, orchestration |
| LLMs | ✅ | GPT-4o / LLaMA across agents |
| RAG | ✅ | Core — doc corpus + concept retrieval |
| Prompt engineering | ✅ | Each agent needs precise role prompts |
| Vector databases | ✅ | Pinecone / Chroma for corpus + memory |
| LangChain | ✅ | Agent chains, RAG pipelines |
| LangGraph | ✅ | Stateful learning loop |
| Multi-agent orchestration | ✅ | 9 agents with handoffs |
| Hugging Face | ✅ | Fine-tuning + open-source LLMs |
| LlamaIndex | ✅ | Document ingestion |
| FastAPI | ✅ | Backend API |
| Docker | ✅ | Containerised deployment |
| Model fine-tuning | ✅ | Concept extraction model |
| Model monitoring & eval | ✅ | Comprehension scoring |
| Azure / AWS / GCP | ✅ | LLM API + cloud hosting |
| Embedding models | ✅ | Core to RAG pipeline |
| Memory management | ✅ | Short (session) + long (progress) term |
| PyTorch / TensorFlow | ✅ | Fine-tuning backbone |
| NLP / Transformer arch | ✅ | Concept graph, dependency detection |
| Responsible AI | ~ | Partial — factual accuracy guardrails |
| PySpark / Databricks | ❌ | Not naturally required |

**Score: 40 / 42**

---

### Unique Angle

No tool currently:
- Diagnoses unknown unknowns from freeform topic input
- Autopsies arbitrary PDFs into a full pedagogical path with concept ordering
- Combines gap detection + resource building + Socratic teaching + spaced repetition in one continuous loop

NotebookLM summarises. Anki requires manual cards. Khan Academy is pre-built. **LearnLoop works on anything, adapts to you.**

---
---

## P2 — Autonomous Life Ops System

**Tagline:** A decision-making engine with internal conflict resolution — not a to-do app.

**Skill score:** 36 / 42 — Rank 2

**Domains:** Productivity · Behaviour · Personal ops

**Status:** Shortlisted ✅ — Current front-runner

---

### Core Idea

A system that takes your goals, habits, calendar, and constraints — and uses **multiple agents that actively disagree and negotiate** to produce your daily plan. The key insight: planning ≠ execution ≠ reflection ≠ constraint enforcement. These are genuinely separate cognitive tasks that require separate agents.

This cannot be replaced by Notion + ChatGPT because:
- A single prompt cannot simultaneously optimise for goals while enforcing constraints while learning from past failures
- The negotiation loop between agents is where the intelligence lives — it's not a feature, it's the architecture

---

### System Architecture

```
User Input (goals, calendar, habits, constraints)
          │
          ▼
    Memory Agent ──────────────────────────────────┐
    (Vector DB: short-term today, long-term trends) │
          │                                         │
          ▼                                         │
   Planner Agent                                    │
   (ideal schedule — no constraints yet)            │
          │                                         │
          ▼                                         │
  Constraint Agent                                  │
  (applies real-world limits, flags violations)     │
          │                                         │
          ▼                                         │
  ┌─────────────────────────────┐                   │
  │   Negotiation Loop          │ ← LangGraph core  │
  │   Planner ↔ Constraint      │                   │
  │   ↔ Reflection              │                   │
  └─────────────────────────────┘                   │
          │                                         │
          ▼                                         │
    Final Plan                                      │
          │                                         │
          ▼                                         │
  Execution Agent                                   │
  (tasks, notifications, tracking)                  │
          │                                         │
          ▼                                         │
  Reflection Agent                                  │
  (RAG on past failures, behaviour patterns)        │
          │                                         │
          └────── Memory Update ───────────────────┘
```

---

### Agents

| Agent | Responsibility | Key Output |
|-------|---------------|-----------|
| Planner agent | Creates optimal schedule based on goals + time availability using RAG on past performance | "Ideal" schedule (unconstrained) |
| Constraint agent | Applies real-world limits: sleep minimum, budget, energy levels, fixed commitments | Modified plan + violations flagged |
| Negotiation agent | Runs iterative loop — Planner vs Constraint vs Reflection — resolves trade-offs | Final negotiated plan |
| Execution agent | Converts plan into tasks and notifications, tracks completion | Task list + completion signals |
| Reflection agent | RAG on past failures and behaviour patterns, feeds back into future plans | Behaviour insights + plan adjustments |
| Memory agent | Maintains short-term (today) and long-term (habits, trends) context in vector DB | Persistent user model |

---

### The Negotiation Loop — Why LangGraph Shines Here

```
Example conflict:
  Planner:     "Schedule workout at 10PM"
  Constraint:  "Violates 7hr sleep minimum — sleep score drops 23%"
  Reflection:  "User has skipped every workout scheduled after 8PM (8/8 times)"
  Negotiator:  "Shift workout to 7AM — historical completion rate 71%"
  Resolution:  Plan updated, trade-off logged to memory
```

This iterative, stateful, multi-party negotiation is exactly the pattern LangGraph's state machine is designed for. No single agent can do this — the conflict is the feature.

---

### Tech Stack

| Component | Technology |
|-----------|-----------|
| Orchestration | LangGraph (negotiation state machine) |
| Agent framework | LangChain |
| Vector DB | Pinecone (long-term memory) + Redis (short-term) |
| LLM | GPT-4o / Azure OpenAI |
| Embeddings | OpenAI `text-embedding-3-small` |
| Backend | FastAPI |
| Deployment | Docker + Kubernetes |
| Monitoring | LangFuse (agent trace monitoring) |
| Notifications | Webhook / push via FastAPI background tasks |

---

### Skill Coverage

| Skill | Covered | Notes |
|-------|---------|-------|
| Python | ✅ | All agents + backend |
| LLMs | ✅ | All 6 agents |
| RAG | ✅ | Planner (past perf.) + Reflection (patterns) |
| Prompt engineering | ✅ | Critical — each agent needs a distinct role prompt |
| Vector databases | ✅ | Memory agent — short + long term |
| LangChain | ✅ | Agent tool use, memory, chains |
| LangGraph | ✅ | **Core showcase** — negotiation loop is a stateful graph |
| Multi-agent orchestration | ✅ | **Core showcase** — 6 agents with conflict resolution |
| Hugging Face | ~ | Optional: open-source LLM for Planner/Reflection |
| LlamaIndex | ~ | Optional: memory indexing for habit data |
| FastAPI | ✅ | Backend + notification endpoints |
| Docker / Kubernetes | ✅ | Each agent containerised |
| Model fine-tuning | ❌ | Not naturally required |
| Model monitoring & eval | ✅ | Reflection loop = natural eval layer |
| Azure / AWS / GCP | ✅ | LLM API + cloud hosting |
| Embedding models | ✅ | Memory agent — habit/goal embeddings |
| Memory management | ✅ | **Core showcase** — explicit short + long term design |
| NLP / Transformer arch | ~ | Implicit in embedding + LLM usage |
| Responsible AI | ✅ | Constraint agent = structural guardrail layer |
| PySpark / Databricks | ❌ | Not required |
| PyTorch / TensorFlow | ❌ | Not required |

**Score: 36 / 42**

---

### Unique Angle

The **negotiation loop** is what makes this un-collapsible to a single prompt:
- Agents must hold contradictory objectives simultaneously
- Resolution requires iterative state — a conversation between agents across multiple turns
- The Reflection agent creates a genuine feedback loop that improves plan quality over time

No existing tool (Notion, Motion, Reclaim.ai, Todoist) does multi-agent internal conflict resolution. They optimise. This system **debates and decides**.

---
---

## Comparison

| Dimension | P1 — LearnLoop | P2 — Life Ops |
|-----------|---------------|---------------|
| Skill score | 40 / 42 | 36 / 42 |
| LangGraph showcase | Stateful learning loop | Negotiation state machine |
| Unique architecture | Gap detection + pedagogy pipeline | Adversarial agent negotiation |
| Fine-tuning | ✅ Yes | ❌ No |
| Demo appeal | Strong (watch gap diagnosis) | Very strong (watch agents argue) |
| Audience | Students, self-learners | Working professionals, anyone |
| Complexity | High (9 agents) | Medium-high (6 agents) |
| Front-runner | — | ✅ Yes |

---

*Last updated: April 2026*
*JDs analysed: Tiso Studio · CloudAngles · Kore.ai (Forward Deployed) · Infosys · Optum*
