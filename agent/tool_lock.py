"""Pins the exact definition of each tool.

The model reads tool descriptions as instructions, so a changed description on the MCP server
can steer the agent. If a definition differs from tools.lock.json, the agent refuses to start the turn.

After a reviewed change:  make lock-tools   (then commit tools.lock.json)
"""
import hashlib
import json
from pathlib import Path

LOCK = Path(__file__).parent / "tools.lock.json"


class ToolChanged(Exception):
    pass


def fingerprint(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, default=str).encode()).hexdigest()


def verify(tools: list, lock: dict[str, str] | None = None) -> None:
    lock = json.loads(LOCK.read_text()) if lock is None else lock
    current = {t.tool_name: fingerprint(t.tool_spec) for t in tools}
    changed = sorted(n for n in lock.keys() | current.keys() if lock.get(n) != current.get(n))
    if changed:
        raise ToolChanged(f"Tool definitions differ from tools.lock.json: {changed}")


if __name__ == "__main__":
    import os

    from strands.tools.mcp import MCPClient

    from guard import ALLOWED_TOOLS

    url = os.environ.get("MCP_URL", "http://localhost:8000/mcp")
    with MCPClient(url=url, tool_filters={"allowed": ALLOWED_TOOLS}) as client:
        found = {t.tool_name: fingerprint(t.tool_spec) for t in client.list_tools_sync()}
    if missing := set(ALLOWED_TOOLS) - found.keys():
        raise SystemExit(f"The MCP server does not offer: {sorted(missing)}")
    LOCK.write_text(json.dumps(found, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {LOCK}")
