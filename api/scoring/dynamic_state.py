"""Dynamic-state multiplier — per-domain factor passed into score_plan.

Two layers (scoring_system.md §5.2):
  1. Deterministic rules_base — 7 signals, additive deltas on a 1.0 baseline.
  2. Mode C LLM adjust — per-domain delta in [-0.5, +0.5] (Gemini 2.5 Flash).
Final value clamped to [DYNAMIC_CLAMP] (default [0.5, 2.0]).

Sign convention: positive delta = press harder (bigger penalties + rewards in
that domain); negative = soften. E.g. sleep_debt_3of7 sets sleep:+0.4 (push
sleep) and fitness:-0.3 (ease off training while recovering).

The LLM adjust path is wired but optional — pass `llm_adjust=None` for the
deterministic-only path. Mode C wiring lives in api/agents/reflection/.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from . import CONFIG, DYNAMIC_CLAMP, LLM_ADJUST_RANGE

DOMAINS = ("fitness", "diet", "learning", "sleep", "career", "mental")


@dataclass
class DynamicStateSignal:
    """Deterministic inputs for rules_base. All optional — missing = no delta."""
    nightly_sleep_hours_last_7: list[float] = field(default_factory=list)
    yesterday_mood: int | None = None         # 1–5
    yesterday_stress: int | None = None       # 1–5
    yesterday_soreness: int | None = None     # 1–5
    yesterday_energy: int | None = None       # 1–5
    adherence_7d: dict[str, float] = field(default_factory=dict)   # domain → 0..1
    streak_days: dict[str, int] = field(default_factory=dict)      # domain → days


@dataclass
class DynamicStateResult:
    multipliers: dict[str, float]               # domain → final clamped value
    rules_fired: list[str]                      # which deterministic rules matched
    deterministic_deltas: dict[str, float]      # pre-LLM, pre-clamp per-domain sum
    llm_deltas: dict[str, float]                # LLM-applied per-domain deltas (clamped)


def _sleep_debt_3of7(s: DynamicStateSignal) -> bool:
    nights = [h for h in s.nightly_sleep_hours_last_7 if h is not None]
    return sum(1 for h in nights if h < 7.0) >= 3


def _mood_low_or_stress_high(s: DynamicStateSignal) -> bool:
    return (s.yesterday_mood is not None and s.yesterday_mood <= 2) or (
        s.yesterday_stress is not None and s.yesterday_stress >= 3
    )


def _soreness_high(s: DynamicStateSignal) -> bool:
    return s.yesterday_soreness is not None and s.yesterday_soreness >= 3


def _low_energy_signal(s: DynamicStateSignal) -> bool:
    """Used to disambiguate struggling vs slacking when adherence < 50%."""
    return (
        (s.yesterday_energy is not None and s.yesterday_energy <= 2)
        or (s.yesterday_mood is not None and s.yesterday_mood <= 2)
        or (s.yesterday_stress is not None and s.yesterday_stress >= 3)
    )


def _apply_named_rule(
    name: str,
    deltas: dict[str, float],
    fired: list[str],
    table: dict,
    domain: str | None = None,
) -> None:
    """Apply a rules_base entry. If `domain` is given, resolve `same_domain`."""
    spec = table.get(name) or {}
    if not spec:
        return
    fired.append(name if domain is None else f"{name}:{domain}")
    for key, delta in spec.items():
        target = domain if key == "same_domain" else key
        if target not in DOMAINS:
            continue
        deltas[target] = deltas.get(target, 0.0) + float(delta)


def _deterministic_deltas(s: DynamicStateSignal) -> tuple[dict[str, float], list[str]]:
    table = (CONFIG.get("dynamic_state") or {}).get("rules_base") or {}
    deltas: dict[str, float] = {d: 0.0 for d in DOMAINS}
    fired: list[str] = []

    if _sleep_debt_3of7(s):
        _apply_named_rule("sleep_debt_3of7", deltas, fired, table)
    if _mood_low_or_stress_high(s):
        _apply_named_rule("mood_low_or_stress_high", deltas, fired, table)
    if _soreness_high(s):
        _apply_named_rule("soreness_high", deltas, fired, table)

    low_energy = _low_energy_signal(s)
    for domain in DOMAINS:
        adh = s.adherence_7d.get(domain)
        if adh is None:
            continue
        if adh < 0.50:
            rule = "adherence_low_struggling" if low_energy else "adherence_low_slacking"
            _apply_named_rule(rule, deltas, fired, table, domain=domain)
        elif adh > 0.85:
            _apply_named_rule("adherence_high", deltas, fired, table, domain=domain)
        if s.streak_days.get(domain, 0) >= 7:
            _apply_named_rule("streak_seven", deltas, fired, table, domain=domain)

    return deltas, fired


def compute_dynamic_state(
    signal: DynamicStateSignal,
    llm_adjust: dict[str, float] | None = None,
) -> DynamicStateResult:
    """Combine deterministic + LLM deltas → clamped per-domain multipliers.

    `llm_adjust` is the Mode C output: dict[domain, delta] each in
    [LLM_ADJUST_RANGE]. Values outside the range are clipped, missing
    domains default to 0.
    """
    det, fired = _deterministic_deltas(signal)

    lo, hi = LLM_ADJUST_RANGE
    llm_clipped: dict[str, float] = {d: 0.0 for d in DOMAINS}
    if llm_adjust:
        for d in DOMAINS:
            v = float(llm_adjust.get(d, 0.0))
            llm_clipped[d] = max(lo, min(hi, v))

    clamp_lo, clamp_hi = DYNAMIC_CLAMP
    out: dict[str, float] = {}
    for d in DOMAINS:
        raw = 1.0 + det[d] + llm_clipped[d]
        out[d] = max(clamp_lo, min(clamp_hi, raw))

    return DynamicStateResult(
        multipliers=out,
        rules_fired=fired,
        deterministic_deltas=det,
        llm_deltas=llm_clipped,
    )


__all__ = [
    "DynamicStateSignal",
    "DynamicStateResult",
    "compute_dynamic_state",
    "DOMAINS",
]
