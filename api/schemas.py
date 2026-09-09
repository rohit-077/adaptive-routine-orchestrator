"""Pydantic v2 schemas — API surface and inter-module data contracts.

Source of truth: docs/architecture/data_model.md §4. Anything added here that
isn't in the doc is flagged with a comment so the doc + code stay in sync.

Used by:
  - FastAPI request/response bodies (api/routers/)
  - Agent structured outputs (api/agents/)
  - Scoring layer inputs (api/scoring/score.py)
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Enums / type aliases
# ---------------------------------------------------------------------------

Domain = Literal["fitness", "diet", "learning", "sleep", "career", "mental"]
RuleTier = Literal["hard", "soft", "preferences"]
Horizon = Literal["day", "week", "month", "quarter"]
BlockKind = Literal[
    "deep_work",
    "shallow",
    "exercise",
    "meal",
    "meal_prep",
    "grocery",
    "sleep",
    "wind_down",
    "nap",
    "meeting",
    "admin",
    "networking",
    "review",
    "rest",
    "mental_offload",
    "mindfulness",
    "social",
    "reflection",
]
DifficultyLevel = Literal["easy", "medium", "hard"]
Posture = Literal["compassion", "neutral", "pressure"]
Intensity = Literal["low", "medium", "high"]


# ---------------------------------------------------------------------------
# Core domain (§1.1–§1.4)
# ---------------------------------------------------------------------------


class Goal(BaseModel):
    id: UUID
    domain: Domain
    title: str
    horizon: Horizon
    priority: int = Field(ge=1, le=5)
    success_metric: str | None = None


class Constraint(BaseModel):
    id: UUID
    kind: Literal["sleep", "budget", "fixed_event", "energy", "custom"]
    spec: dict
    hard: bool = False


class Block(BaseModel):
    start: datetime
    end: datetime
    kind: BlockKind
    goal_id: UUID | None = None
    title: str
    reason: str
    # Extensions beyond data_model.md §4 — see §4 update notes.
    tags: list[str] = Field(default_factory=list)
    intensity: Intensity | None = None


class Decision(BaseModel):
    change: str
    reason: str


class Violation(BaseModel):
    block_index: int
    constraint_id: UUID
    severity: Literal["soft", "hard"]
    message: str


class Insight(BaseModel):
    body: str
    evidence_kind: Literal["pattern", "completion", "checkin"]
    weight: float


class NegotiationTurn(BaseModel):
    iteration: int
    agent: Literal["planner", "constraint", "reflection", "negotiator"]
    output: dict


class Plan(BaseModel):
    id: UUID
    plan_date: date
    status: Literal["draft", "accepted", "escalated", "superseded"]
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
    status: Literal["scheduled", "done", "skipped", "partial", "superseded"]


class Completion(BaseModel):
    task_id: UUID
    status: Literal["done", "skipped", "partial"]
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


# ---------------------------------------------------------------------------
# Rules & Tips (§11–§12 of domain_templates.md)
# ---------------------------------------------------------------------------

RuleEnforcementKind = Literal["time_window", "spacing", "forbid_kind", "forbid_tag", "custom"]


class RuleEnforcement(BaseModel):
    kind: RuleEnforcementKind
    spec: dict | None = None


class Rule(BaseModel):
    id: str
    text: str
    rationale: str
    enforcement: RuleEnforcement
    tier: RuleTier
    disabled: bool = False


class DomainRules(BaseModel):
    domain: Domain
    hard: list[Rule]
    soft: list[Rule]
    preferences: list[Rule]


class Tip(BaseModel):
    id: str
    text: str
    trigger: str | None = None


class RuleOverrideIn(BaseModel):
    rule_id: str
    disabled: bool = True
    reason: str | None = None


class TipOfTheDay(BaseModel):
    tip_id: str
    text: str
    domain: Domain


# ---------------------------------------------------------------------------
# Scoring (scoring_system.md)
# ---------------------------------------------------------------------------


class Difficulty(BaseModel):
    fitness: DifficultyLevel = "medium"
    diet: DifficultyLevel = "medium"
    learning: DifficultyLevel = "medium"
    sleep: DifficultyLevel = "medium"
    career: DifficultyLevel = "medium"
    mental: DifficultyLevel = "medium"


class DynamicState(BaseModel):
    state_date: date
    multipliers: dict[Domain, float]
    rules_base: dict[Domain, float]
    llm_adjust: dict[Domain, float]
    posture: dict[Domain, Posture]
    rationale: dict[Domain, str]
    signals: dict[Domain, list[str]]
    triggers: list[dict]
    reflection_failed: bool = False


class DomainStateAdjustment(BaseModel):
    domain: Domain
    adjustment: float = Field(ge=-0.5, le=0.5)
    posture: Posture
    rationale: str
    signals: list[str]


class ScoredViolation(BaseModel):
    source: Literal["constraint", "rule_hard", "rule_soft"]
    rule_id: str | None
    block_index: int | None
    severity: float
    base_penalty: float
    category_multiplier: float
    difficulty_multiplier: float
    dynamic_state_multiplier: float
    penalty: float
    detail: str


class PlanScoring(BaseModel):
    net_penalty: float
    max_possible_penalty: float
    adherence_pct: float = Field(ge=0, le=1)
    hard_violations: int
    soft_violations: int
    rewards: float
    breakdown: list[ScoredViolation]
    difficulty_snapshot: dict[Domain, DifficultyLevel]
    overrides_snapshot: list[str]
    dynamic_state_id: UUID
    scoring_config_version: str
    plan_version: str


class UserMetric(BaseModel):
    effective_date: date
    bodyweight_kg: float | None = None
    calorie_target: int | None = None
    source: Literal["user", "import", "system"] = "user"


class PauseRequest(BaseModel):
    paused_until: date | None


# ---------------------------------------------------------------------------
# Agent I/O contracts not in data_model.md §4 (sourced from agent_prompts.md)
# Pattern/PatternBatch — Reflection §3; ExecutionAction — Execution §5.
# ---------------------------------------------------------------------------


class Pattern(BaseModel):
    id: str | None = None
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    domains: list[Domain] = Field(default_factory=list)


class PatternUpdate(BaseModel):
    id: str
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)


class PatternBatch(BaseModel):
    new_patterns: list[Pattern] = Field(default_factory=list)
    updates: list[PatternUpdate] = Field(default_factory=list)
    retired: list[str] = Field(default_factory=list)


ExecutionActionKind = Literal[
    "nudge_copy",
    "partial_interpret",
    "modify_route",
    "tip_of_the_day",
    "noop",
]


class ExecutionAction(BaseModel):
    kind: ExecutionActionKind
    payload: dict = Field(default_factory=dict)
    reason: str | None = None
