"""POST /api/v1/admin/reflection/synthesize — dev/demo only.

Spec: api_contract.md §6.

Manually triggers the Reflection Agent's Mode B (pattern synthesis) for the
current user. Normally runs via the nightly scheduler. Guarded the same way
as the X-User-Id auth bypass (see `_deps.py`): requires `app_env` in
{"dev","test"} AND `settings.allow_dev_auth_bypass` — returns 404 otherwise.
"""

from __future__ import annotations

import logging
from datetime import date as date_cls
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import settings
from ..db import models
from ..services import persistence
from ..services.reflection_jobs import run_pattern_synthesis
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


class SynthIn(BaseModel):
    since: date_cls | None = None
    dry_run: bool = False


@router.post("/reflection/synthesize", response_model=dict[str, Any])
def synthesize(
    payload: SynthIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    if not (settings.app_env in {"dev", "test"} and settings.allow_dev_auth_bypass):
        raise HTTPException(status_code=404, detail="Not found")
    if s.get(models.User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")

    inputs = persistence.pattern_inputs(user_id)
    batch = run_pattern_synthesis(user_id=user_id, **inputs)

    new_count = len(batch.new_patterns)
    upd_count = len(batch.updates)
    ret_count = len(batch.retired)

    if not payload.dry_run:
        persistence.pattern_persist(user_id, batch)

    log.info(
        "admin.synthesize: user=%s new=%d upd=%d ret=%d dry=%s",
        user_id,
        new_count,
        upd_count,
        ret_count,
        payload.dry_run,
    )
    return {
        "new_patterns": new_count,
        "updated_patterns": upd_count,
        "retired_patterns": ret_count,
        "new_insights": 0,  # insight generation lives downstream of patterns
        "dry_run": payload.dry_run,
    }


__all__ = ["router"]
