"""Seed-pattern + domain-template loader.

Reads `api/domains/*.yaml` (one file per domain), validates the shape, then:

  1. Writes each `seed_patterns[]` entry to `domain_patterns` with
     `user_id = SEED_USER_ID` (all-zeros UUID per data_model.md §1.11).
  2. Mirrors each row to Pinecone namespace `seed` via
     `services.memory.upsert_pattern` so Mode A retrieval can find them.

Idempotent: a pattern is identified by `(user_id, domain, body)`. Re-running
does NOT duplicate rows — existing rows reuse their id; new bodies are added.
Removed bodies are NOT auto-deleted (operator decision; templates are
versioned, deletion would break historical traceability).

Templates themselves (rules, tips, planner_hints) are returned in-memory by
`load_templates()` and are NOT persisted — per §11 they live in code as
deterministic catalogues joined by id at request time.

Run as a script:
    python -m api.seed
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from .db.models import DomainPattern
from .db.session import SessionLocal
from .services.memory import SEED_USER_ID, upsert_pattern

log = logging.getLogger(__name__)

DOMAINS_DIR = Path(__file__).parent / "domains"
EXPECTED_DOMAINS = {"fitness", "diet", "learning", "sleep", "career", "mental"}


# ---------------------------------------------------------------------------
# Pydantic schema (domain_templates.md §0 + §11 — "Bad template = boot failure")
# ---------------------------------------------------------------------------
# These are YAML-load shapes, separate from the runtime Rule/Tip in schemas.py
# (those carry `tier`/`disabled` post-merge fields the YAML doesn't). Strict
# mode catches typos like `text:` vs `txt:` at boot rather than at request time.

class _TemplateRuleEnforcement(BaseModel):
    kind: Literal["time_window", "spacing", "forbid_kind", "forbid_tag", "custom"]
    spec: dict[str, Any] | None = None


class _TemplateRule(BaseModel):
    model_config = {"extra": "forbid"}
    id: str
    text: str
    rationale: str
    enforcement: _TemplateRuleEnforcement


class _TemplateRules(BaseModel):
    model_config = {"extra": "forbid"}
    hard: list[_TemplateRule] = Field(default_factory=list)
    soft: list[_TemplateRule] = Field(default_factory=list)
    preferences: list[_TemplateRule] = Field(default_factory=list)


class _TemplateTip(BaseModel):
    model_config = {"extra": "forbid"}
    id: str
    text: str
    trigger: str | None = None


class _TemplateGoal(BaseModel):
    model_config = {"extra": "forbid"}
    title: str
    horizon: Literal["day", "week", "month", "quarter"]
    success_metric: str
    priority_default: int = Field(ge=1, le=5)


class _TemplateConstraint(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str
    spec: dict[str, Any] | None = None
    hard: bool = False


class _TemplatePlannerHints(BaseModel):
    # `preferred_times` shape varies (list[{bucket,score}] vs dict keyed by
    # block kind / meal) — keep permissive but require its presence.
    preferred_times: Any
    typical_duration_min: list[int]
    min_spacing_hours: int
    dependencies: list[str] = Field(default_factory=list)

    @field_validator("typical_duration_min")
    @classmethod
    def _two_ints(cls, v: list[int]) -> list[int]:
        if len(v) != 2 or v[0] > v[1]:
            raise ValueError("typical_duration_min must be [low, high] with low<=high")
        return v


class DomainTemplate(BaseModel):
    """Strict shape for `api/domains/<id>.yaml`. Mirrors §0 schema."""
    model_config = {"extra": "forbid"}
    id: Literal["fitness", "diet", "learning", "sleep", "career", "mental"]
    label: str
    icon: str
    default_goal: _TemplateGoal
    default_constraints: list[_TemplateConstraint] = Field(default_factory=list)
    rules: _TemplateRules
    tips: list[_TemplateTip] = Field(default_factory=list)
    block_kinds: list[str] = Field(default_factory=list)
    planner_hints: _TemplatePlannerHints
    seed_patterns: list[str] = Field(default_factory=list)
    demo_goal_examples: list[str] = Field(default_factory=list)


def load_templates(path: Path = DOMAINS_DIR) -> dict[str, DomainTemplate]:
    """Load and validate every `*.yaml` under `api/domains/`.

    Returns `{domain_id: DomainTemplate}`. Raises ValidationError on schema
    violations and ValueError on missing/duplicate domains (fail-fast, per §11
    "Bad template = boot failure").
    """
    out: dict[str, DomainTemplate] = {}
    errors: list[str] = []
    for yaml_file in sorted(path.glob("*.yaml")):
        with yaml_file.open(encoding="utf-8") as f:
            doc = yaml.safe_load(f)
        if not isinstance(doc, dict) or "domain" not in doc:
            errors.append(f"{yaml_file.name}: missing top-level `domain:` key")
            continue
        try:
            tmpl = DomainTemplate.model_validate(doc["domain"])
        except ValidationError as exc:
            errors.append(f"{yaml_file.name}:\n{exc}")
            continue
        if tmpl.id != yaml_file.stem:
            errors.append(
                f"{yaml_file.name}: id={tmpl.id!r} doesn't match filename"
            )
            continue
        out[tmpl.id] = tmpl

    missing = EXPECTED_DOMAINS - out.keys()
    if missing:
        errors.append(f"missing domain templates: {sorted(missing)}")
    if errors:
        raise ValueError("domain template validation failed:\n  - " + "\n  - ".join(errors))
    return out


def seed_patterns(templates: dict[str, DomainTemplate]) -> int:
    """Persist seed patterns to Postgres + Pinecone. Returns count written.

    Idempotency:
      - Postgres: SELECT existing rows for (SEED_USER_ID, domain, body); insert only new ones.
      - Pinecone: upsert is by id, so re-running with the same row id is a no-op.
    """
    written = 0
    pinecone_ok = 0
    with SessionLocal() as session:
        for domain_id, tmpl in templates.items():
            bodies: list[str] = list(tmpl.seed_patterns)
            if not bodies:
                continue

            existing = {
                row.body: row
                for row in session.query(DomainPattern)
                .filter(
                    DomainPattern.user_id == SEED_USER_ID,
                    DomainPattern.domain == domain_id,
                )
                .all()
            }

            for body in bodies:
                row = existing.get(body)
                if row is None:
                    row = DomainPattern(
                        user_id=SEED_USER_ID,
                        domain=domain_id,
                        body=body,
                        weight=1.0,
                    )
                    session.add(row)
                    session.flush()  # populate row.id
                    written += 1

                if upsert_pattern(
                    pattern_id=row.id,
                    user_id=UUID(str(SEED_USER_ID)),
                    domain=domain_id,
                    body=body,
                    weight=float(row.weight),
                ):
                    pinecone_ok += 1

        session.commit()

    log.info(
        "seed: wrote %d new pattern rows to Postgres; %d mirrored to Pinecone",
        written, pinecone_ok,
    )
    return written


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        templates = load_templates()
    except Exception as exc:
        log.error("seed: template load failed: %s", exc)
        return 2
    log.info("seed: loaded %d templates: %s", len(templates), sorted(templates))
    try:
        seed_patterns(templates)
    except Exception as exc:
        log.error("seed: persistence failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
