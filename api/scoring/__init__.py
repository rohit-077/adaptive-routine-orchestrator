"""ARO scoring package — boot validation + public loaders.

On import, this module loads `config.yaml` + `rules.yaml` and asserts:

  (a) every rule_id in rules.yaml has a registered severity (hard/soft) or
      satisfaction (preferences) function in severity.py;
  (b) every entry in `non_scaling_rules` (config.yaml) has
      `difficulty_scaling: false` in rules.yaml — and vice versa, no rule
      sets `difficulty_scaling: false` without being on the allowlist;
  (c) hard rules belong to base 20–40 and soft rules to base 5–15
      (calibration check; warns, does not raise);
  (d) every domain referenced is in the canonical Domain literal.

Mismatch raises RuntimeError at import — silent runtime failures here
would corrupt every penalty calculation downstream.

Source: docs/architecture/scoring_system.md §10.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from . import severity as _sev

log = logging.getLogger(__name__)

_PKG_DIR = Path(__file__).parent
_CONFIG_PATH = _PKG_DIR / "config.yaml"
_RULES_PATH = _PKG_DIR / "rules.yaml"

CANONICAL_DOMAINS = {"fitness", "diet", "learning", "sleep", "career", "mental"}


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise RuntimeError(f"{path.name}: top-level must be a mapping")
    return data


CONFIG: dict[str, Any] = _load_yaml(_CONFIG_PATH)
RULES: dict[str, Any] = _load_yaml(_RULES_PATH)


def _validate() -> None:
    errors: list[str] = []
    warnings: list[str] = []

    # Config sanity
    for key in (
        "scoring_config_version",
        "hard_severity_cap",
        "difficulty_multiplier",
        "category_multiplier",
        "dynamic_state",
        "weekly_correction",
        "non_scaling_rules",
    ):
        if key not in CONFIG:
            errors.append(f"config.yaml missing required key: {key}")

    if errors:
        raise RuntimeError("scoring config invalid:\n  - " + "\n  - ".join(errors))

    allowlist: set[str] = set(CONFIG["non_scaling_rules"])
    sev_names = _sev.severity_names()
    sat_names = _sev.satisfaction_names()

    seen_ids: set[str] = set()

    def check_rule(entry: dict[str, Any], tier: str) -> None:
        rid = entry.get("rule_id")
        if not rid:
            errors.append(f"{tier} entry missing rule_id: {entry!r}")
            return
        if rid in seen_ids:
            errors.append(f"duplicate rule_id across tiers: {rid}")
        seen_ids.add(rid)

        domain = entry.get("domain")
        if domain not in CANONICAL_DOMAINS:
            errors.append(f"{rid}: unknown domain {domain!r}")

        scaling = entry.get("difficulty_scaling")
        if scaling is None:
            errors.append(f"{rid}: missing difficulty_scaling")
        elif scaling is False and rid not in allowlist:
            errors.append(
                f"{rid}: difficulty_scaling=false but not in "
                f"config.non_scaling_rules allowlist"
            )
        elif scaling is True and rid in allowlist:
            errors.append(
                f"{rid}: in non_scaling_rules allowlist but "
                f"difficulty_scaling=true"
            )

        if tier in ("hard", "soft"):
            fn = entry.get("severity_function")
            if not fn:
                errors.append(f"{rid}: missing severity_function")
            elif fn not in sev_names:
                errors.append(
                    f"{rid}: severity_function {fn!r} not registered "
                    f"in severity.py"
                )
            base = entry.get("base_penalty")
            if base is None:
                errors.append(f"{rid}: missing base_penalty")
            elif tier == "hard" and not (20 <= base <= 40):
                warnings.append(f"{rid}: hard base_penalty {base} outside 20–40")
            elif tier == "soft" and not (5 <= base <= 15):
                warnings.append(f"{rid}: soft base_penalty {base} outside 5–15")
        else:  # preferences
            fn = entry.get("satisfaction_function")
            if not fn:
                errors.append(f"{rid}: missing satisfaction_function")
            elif fn not in sat_names:
                errors.append(
                    f"{rid}: satisfaction_function {fn!r} not registered "
                    f"in severity.py"
                )
            if entry.get("weight") is None:
                errors.append(f"{rid}: missing weight")

    for tier in ("hard", "soft", "preferences"):
        for entry in RULES.get(tier, []) or []:
            check_rule(entry, tier)

    # Reverse check: every allowlist entry must exist in rules.yaml
    rule_ids_present = seen_ids
    for rid in allowlist:
        if rid not in rule_ids_present:
            errors.append(f"non_scaling_rules entry {rid!r} has no rules.yaml row")

    for w in warnings:
        log.warning("scoring calibration: %s", w)

    if errors:
        raise RuntimeError(
            "scoring rules invalid; fix before boot:\n  - "
            + "\n  - ".join(errors)
        )


_validate()


# Public exports ------------------------------------------------------------

HARD_SEVERITY_CAP: float = float(CONFIG["hard_severity_cap"])
DIFFICULTY_MULTIPLIER: dict[str, float] = dict(CONFIG["difficulty_multiplier"])
CATEGORY_MULTIPLIER: dict[str, float] = dict(CONFIG["category_multiplier"])
DYNAMIC_CLAMP: tuple[float, float] = (
    float(CONFIG["dynamic_state"]["clamp_min"]),
    float(CONFIG["dynamic_state"]["clamp_max"]),
)
LLM_ADJUST_RANGE: tuple[float, float] = (
    float(CONFIG["dynamic_state"]["llm_adjust_min"]),
    float(CONFIG["dynamic_state"]["llm_adjust_max"]),
)
WEEKLY_DECAY_EXP: float = float(CONFIG["weekly_correction"]["decay_curve_exponent"])
SCORING_CONFIG_VERSION: str = str(CONFIG["scoring_config_version"])


def rule_index() -> dict[str, dict[str, Any]]:
    """Flat rule_id → entry mapping (with tier injected)."""
    out: dict[str, dict[str, Any]] = {}
    for tier in ("hard", "soft", "preferences"):
        for entry in RULES.get(tier, []) or []:
            out[entry["rule_id"]] = {**entry, "tier": tier}
    return out


__all__ = [
    "CONFIG",
    "RULES",
    "HARD_SEVERITY_CAP",
    "DIFFICULTY_MULTIPLIER",
    "CATEGORY_MULTIPLIER",
    "DYNAMIC_CLAMP",
    "LLM_ADJUST_RANGE",
    "WEEKLY_DECAY_EXP",
    "SCORING_CONFIG_VERSION",
    "rule_index",
]
