"""Release gate for governance/agent.json. Exit code 1 blocks the release."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parent.parent
DRILL_EVERY = timedelta(days=90)
REVIEW_EVERY = timedelta(days=183)
STAGES = {"design", "build", "prove", "pilot", "live", "paused", "retired"}  # see docs/LIFECYCLE.md
RELEASABLE = {"pilot", "live"}


def problems(record: dict, allowed: list[str], locked: list[str], today: date) -> list[str]:
    found = [f"{key} is not filled in" for key, value in record.items() if "REPLACE" in json.dumps(value)]
    if not sorted(record["tools"]) == sorted(allowed) == sorted(locked):
        found.append("tools differ between agent.json, guard.py and tools.lock.json")
    if not found:
        try:
            review = date.fromisoformat(record["review_by"])
            drill = date.fromisoformat(record["last_kill_switch_drill"])
        except ValueError as exc:
            return [f"bad date: {exc}"]
        if review < today:
            found.append("the review date has passed")
        if review > today + REVIEW_EVERY:
            found.append("the review date is more than 6 months away")
        if not today - DRILL_EVERY <= drill <= today:
            found.append("the kill switch was not drilled in the last 90 days")
        if record["risk_tier"] not in {"low", "medium", "high"}:
            found.append("risk_tier must be low, medium or high")
        if record["stage"] not in STAGES:
            found.append(f"stage must be one of {sorted(STAGES)}")
        elif record["stage"] not in RELEASABLE:
            found.append(f"stage is {record['stage']}; only pilot or live agents go to prod")
    return found


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "agent"))
    from guard import ALLOWED_TOOLS

    issues = problems(
        json.loads((ROOT / "governance/agent.json").read_text()), ALLOWED_TOOLS,
        list(json.loads((ROOT / "agent/tools.lock.json").read_text())), date.today(),
    )
    print("\n".join(f"BLOCKED: {i}" for i in issues) or "governance record ok")
    sys.exit(1 if issues else 0)
