"""GET /api/v1/rules + PATCH /api/v1/rules/{rule_id}.

Spec: api_contract.md §3.

The catalogue is loaded from `api/domains/*.yaml` (templates) — joined with
`user_rule_overrides` for per-user disable state. Hard rules are NOT
toggleable (`user_toggleable=false`); PATCH on a hard rule returns 422
with `RULE_NOT_TOGGLEABLE`.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..db import models
from ..seed import load_templates
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/rules", tags=["rules"])

Tier = Literal["hard", "soft", "preferences"]


class RuleOut(BaseModel):
    id: str
    text: str
    rationale: str
    enforcement: dict[str, Any]
    tier: str
    disabled: bool
    user_toggleable: bool
    disabled_reason: str | None = None


class DomainRulesOut(BaseModel):
    domain: str
    hard: list[RuleOut]
    soft: list[RuleOut]
    preferences: list[RuleOut]


class RulePatchIn(BaseModel):
    disabled: bool
    reason: str | None = None


class RulePatchOut(BaseModel):
    rule_id: str
    disabled: bool
    updated_at: str


def _build_rules_for_domain(
    domain_id: str, templates, overrides: dict[str, models.UserRuleOverride]
) -> DomainRulesOut:
    tmpl = templates[domain_id]

    def _wrap(rules, tier: str) -> list[RuleOut]:
        out: list[RuleOut] = []
        for r in rules:
            ov = overrides.get(r.id)
            disabled = bool(ov.disabled) if ov is not None else False
            out.append(
                RuleOut(
                    id=r.id,
                    text=r.text,
                    rationale=r.rationale,
                    enforcement={
                        "kind": r.enforcement.kind,
                        "spec": r.enforcement.spec,
                    },
                    tier=tier,
                    disabled=disabled,
                    user_toggleable=(tier != "hard"),
                    disabled_reason=(ov.reason if ov is not None else None),
                )
            )
        return out

    return DomainRulesOut(
        domain=domain_id,
        hard=_wrap(tmpl.rules.hard, "hard"),
        soft=_wrap(tmpl.rules.soft, "soft"),
        preferences=_wrap(tmpl.rules.preferences, "preferences"),
    )


@router.get("", response_model=list[DomainRulesOut])
def list_rules(
    domain: str | None = Query(default=None),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> list[DomainRulesOut]:
    templates = load_templates()
    if domain is not None and domain not in templates:
        raise HTTPException(status_code=404, detail=f"Unknown domain: {domain}")

    overrides_rows = (
        s.execute(
            select(models.UserRuleOverride).where(
                models.UserRuleOverride.user_id == user_id,
            )
        )
        .scalars()
        .all()
    )
    overrides = {o.rule_id: o for o in overrides_rows}

    domains = [domain] if domain else sorted(templates.keys())
    return [_build_rules_for_domain(d, templates, overrides) for d in domains]


def _resolve_rule(rule_id: str, templates) -> tuple[str, str] | None:
    """Return (domain, tier) for the rule_id, or None if unknown."""
    for domain_id, tmpl in templates.items():
        for tier, rules in (
            ("hard", tmpl.rules.hard),
            ("soft", tmpl.rules.soft),
            ("preferences", tmpl.rules.preferences),
        ):
            for r in rules:
                if r.id == rule_id:
                    return (domain_id, tier)
    return None


@router.patch("/{rule_id}", response_model=RulePatchOut)
def update_rule(
    rule_id: str,
    payload: RulePatchIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> RulePatchOut:
    templates = load_templates()
    resolved = _resolve_rule(rule_id, templates)
    if resolved is None:
        raise HTTPException(status_code=404, detail=f"Rule not found: {rule_id}")
    domain_id, tier = resolved
    if tier == "hard":
        raise HTTPException(
            status_code=422,
            detail={
                "code": "RULE_NOT_TOGGLEABLE",
                "rule_id": rule_id,
                "message": "Hard rules are not user-toggleable.",
            },
        )

    now = datetime.now(UTC)
    stmt = (
        pg_insert(models.UserRuleOverride)
        .values(
            user_id=user_id,
            domain=domain_id,
            rule_id=rule_id,
            tier=tier,
            disabled=payload.disabled,
            reason=payload.reason,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["user_id", "rule_id"],
            set_={
                "disabled": payload.disabled,
                "reason": payload.reason,
                "tier": tier,
                "domain": domain_id,
                "updated_at": now,
            },
        )
        .returning(models.UserRuleOverride.updated_at)
    )
    updated_at = s.execute(stmt).scalar_one()
    s.commit()
    return RulePatchOut(
        rule_id=rule_id,
        disabled=payload.disabled,
        updated_at=updated_at.isoformat(),
    )


__all__ = ["router"]
