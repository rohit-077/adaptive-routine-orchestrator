"""Time a single propose_plan call with synthetic onboarding inputs.

Run: python scripts/check_planner.py
"""
from __future__ import annotations

import time
import sys
from datetime import date

from api.agents import planner


def main() -> int:
    user_profile = {
        "id": "00000000-0000-0000-0000-000000000001",
        "tz": "UTC",
        "wake_time": "07:00",
        "domains": ["fitness", "learning"],
        "notification_frequency": "medium",
    }
    goals = [
        {"id": "g1", "domain": "fitness", "title": "Run 3x/week",
         "horizon": "weekly", "priority": 1},
        {"id": "g2", "domain": "learning", "title": "Finish course",
         "horizon": "weekly", "priority": 2},
    ]
    constraints: list[dict] = []
    print("Calling propose_plan...")
    t0 = time.monotonic()
    try:
        plan, extras = planner.propose_plan(
            user_profile=user_profile,
            goals=goals,
            constraints=constraints,
            plan_date=date.today(),
        )
    except Exception as e:  # noqa: BLE001
        elapsed = time.monotonic() - t0
        print(f"FAIL after {elapsed:.1f}s: {type(e).__name__}: {e}")
        return 1
    elapsed = time.monotonic() - t0
    print(f"OK in {elapsed:.1f}s — {len(plan.blocks)} blocks, "
          f"{len(extras.get('unplaced', []))} unplaced, "
          f"{len(extras.get('soft_violations', []))} soft violations")
    for b in plan.blocks[:3]:
        print(f"  - {b.kind}: {b.start} → {b.end}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
