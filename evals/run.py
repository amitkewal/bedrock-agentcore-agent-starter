"""Release gate: asks the deployed agent each golden question. Exit code 1 blocks the release.

    AGENT_URL=... AGENT_TOKEN=... python evals/run.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent))
from client import ask  # noqa: E402


def problems(case: dict, events: list[dict]) -> list[str]:
    answer = "".join(e["text"] for e in events if e["type"] == "text").lower()
    used = {e["name"] for e in events if e["type"] == "tool"}
    found = [f"did not call {t}" for t in case["tools"] if t not in used]
    found += [f"called {t}" for t in case.get("forbidden_tools", []) if t in used]
    found += [f"missing '{w}'" for w in case["must"] if w.lower() not in answer]
    found += [f"contains '{w}'" for w in case["must_not"] if w.lower() in answer]
    if not events or events[-1]["type"] != "done":
        found.append(f"ended with {events[-1] if events else 'nothing'}")
    return found


if __name__ == "__main__":
    cases = [json.loads(line) for line in (ROOT / "golden.jsonl").read_text().splitlines() if line]
    failed = 0
    for case in cases:
        issues = problems(case, list(ask(case["prompt"])))
        failed += bool(issues)
        print(f"{'FAIL' if issues else 'pass'}  {case['id']:18} {'; '.join(issues)}")
    print(f"{len(cases) - failed}/{len(cases)} passed")
    sys.exit(1 if failed else 0)
