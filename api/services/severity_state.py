"""Builds the `SeveritySignal` that scoring/severity.py functions read.

Previously `run_negotiation()`'s `severity_state` kwarg was never set by any
caller (`_load_planner_inputs` in persistence.py never populated it), so
every severity/satisfaction function that reads `state.*` silently no-opped
in production — only pure `plan.blocks`-shape rules ever fired. This module
is the fix: `build_severity_signal()` is called from `_load_planner_inputs`
and sources each field from data that already exists (checkins, calendar
events, plan history) or from the previous night's check-in answers for
signals ARO has no other way to observe (caffeine, screen time, phone use,
social contact, recall/spaced-review, sunlight, meal-time consistency,
actual bedtime) — see `api/routers/checkins.py`'s `CheckinIn.answers`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from datetime import date as date_cls
from datetime import time as time_cls
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models
from ..scoring.severity import SeveritySignal


def _parse_hhmm(s: str) -> time_cls:
    h, m = s.split(":", 1)
    return time_cls(int(h), int(m))


def _local_datetime(d: date_cls, t: time_cls, tz: ZoneInfo) -> datetime:
    return datetime.combine(d, t, tzinfo=tz).astimezone(UTC)


def _parse_note_answers(note: str | None) -> dict[str, str]:
    """`checkins.note` is a JSON blob of {"answers": [{"q","a",...}, ...]}
    per `CheckinIn` (see routers/checkins.py) — flatten to {q: a}."""
    if not note:
        return {}
    try:
        blob = json.loads(note)
    except (TypeError, ValueError):
        return {}
    out: dict[str, str] = {}
    for a in blob.get("answers") or []:
        q, val = a.get("q"), a.get("a")
        if q and val is not None:
            out[q] = val
    return out


def _flag(answers: dict[str, str], key: str) -> bool | None:
    """None = not logged (advisory), not "false"."""
    v = answers.get(key)
    if v is None:
        return None
    return v.strip().lower() in ("true", "yes", "1")


def _week_plan_blocks(s: Session, uid, start: date_cls, end: date_cls) -> list[list[Any]]:
    return list(
        s.execute(
            select(models.Plan.blocks).where(
                models.Plan.user_id == uid,
                models.Plan.status == "accepted",
                models.Plan.plan_date >= start,
                models.Plan.plan_date < end,
            )
        )
        .scalars()
        .all()
    )


def _count_blocks_by_kind(s: Session, uid, start: date_cls, end: date_cls, kind: str) -> int:
    count = 0
    for blocks in _week_plan_blocks(s, uid, start, end):
        for b in blocks or []:
            if isinstance(b, dict) and b.get("kind") == kind:
                count += 1
    return count


def _has_block_tag(s: Session, uid, start: date_cls, end: date_cls, tag: str) -> bool:
    for blocks in _week_plan_blocks(s, uid, start, end):
        for b in blocks or []:
            if isinstance(b, dict) and tag in (b.get("tags") or []):
                return True
    return False


def build_severity_signal(
    s: Session,
    user: models.User,
    plan_date: date_cls,
    *,
    cons_rows: list[models.Constraint] | None = None,
    cal_rows: list[models.CalendarEvent] | None = None,
) -> SeveritySignal:
    uid = user.id
    tz = ZoneInfo(user.tz or "Asia/Kolkata")
    yesterday = plan_date - timedelta(days=1)

    yesterday_checkin = s.execute(
        select(models.CheckIn).where(
            models.CheckIn.user_id == uid,
            models.CheckIn.checkin_date == yesterday,
        )
    ).scalar_one_or_none()

    answers = _parse_note_answers(yesterday_checkin.note if yesterday_checkin else None)

    actual_bedtime: time_cls | None = None
    bedtime_raw = answers.get("bedtime_actual")
    if bedtime_raw:
        try:
            actual_bedtime = _parse_hhmm(bedtime_raw)
        except (ValueError, TypeError):
            actual_bedtime = None

    sleep_window_start: datetime | None = None
    for c in cons_rows or []:
        if c.kind == "sleep" and c.deleted_at is None:
            raw = dict(c.spec or {}).get("window_start")
            if raw:
                sleep_window_start = _local_datetime(plan_date, _parse_hhmm(raw), tz)
            break

    week_start = plan_date - timedelta(days=7)
    prior_week_start = plan_date - timedelta(days=14)

    return SeveritySignal(
        yesterday_checkin=yesterday_checkin,
        sleep_window_start=sleep_window_start,
        fixed_events=list(cal_rows) if cal_rows is not None else [],
        weekly_fitness_sessions=_count_blocks_by_kind(s, uid, week_start, plan_date, "exercise"),
        weekly_fitness_sessions_prior=_count_blocks_by_kind(
            s,
            uid,
            prior_week_start,
            week_start,
            "exercise",
        ),
        weekly_skill_block_present=_has_block_tag(s, uid, week_start, plan_date, "skill"),
        weekly_networking_done=_count_blocks_by_kind(
            s,
            uid,
            week_start,
            plan_date,
            "networking",
        )
        > 0,
        reflection_logged_today=yesterday_checkin is not None,
        caffeine_after_14=_flag(answers, "caffeine_after_14"),
        screen_within_45min_of_sleep=_flag(answers, "screen_before_sleep"),
        phone_present_during_deepwork=_flag(answers, "phone_during_deepwork"),
        social_contact_24h=_flag(answers, "social_contact_24h"),
        recall_logged=_flag(answers, "recall_logged"),
        reviewed_within_48h=_flag(answers, "spaced_review_done"),
        sunlight_within_60min=_flag(answers, "sunlight_within_60min"),
        meal_times_consistent=_flag(answers, "meal_times_consistent"),
        actual_bedtime=actual_bedtime,
    )


__all__ = ["build_severity_signal"]
