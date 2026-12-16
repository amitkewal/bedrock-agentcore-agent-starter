"""Checks every tool call before it runs. Plain code, so the model cannot talk its way past it."""
import hashlib
import json
import logging
from collections import Counter

from strands.hooks import BeforeToolCallEvent, HookProvider, HookRegistry

log = logging.getLogger("nav_agent.guard")

# The agent can only ever see and call these tools, whatever else the MCP server offers.
ALLOWED_TOOLS = ["list_nav_breaks", "get_break_details", "propose_adjustment"]
WRITE_TOOLS = {"propose_adjustment"}

# Limits for one user message
MAX_CALLS = 12
MAX_WRITES = 1
MAX_SAME_CALL = 2
MAX_BLOCKS = 3  # after this many refusals the whole turn is stopped


class GuardStopped(Exception):
    """The agent kept asking for things it may not do."""


class ToolGuard(HookProvider):
    """One instance per turn. Logs every decision; alarms in infra/alarms.tf read these lines."""

    def __init__(self, actor: str, session_id: str, ref: str):
        self.who = {"actor": actor, "session": session_id, "ref": ref}
        self.seen: Counter = Counter()
        self.calls = self.writes = self.blocks = 0
        self.stopped = False  # Strands wraps exceptions, so app.py checks this flag instead

    def register_hooks(self, registry: HookRegistry, **_) -> None:
        registry.add_callback(BeforeToolCallEvent, self.check)

    def check(self, event: BeforeToolCallEvent) -> None:
        name = event.tool_use["name"]
        args = hashlib.sha256(
            json.dumps([name, event.tool_use["input"]], sort_keys=True, default=str).encode()
        ).hexdigest()[:16]
        reason = self.reason_to_block(name, args)
        record = json.dumps({"tool": name, "args_sha": args, "reason": reason, **self.who})
        if reason is None:
            log.info("TOOL_CALL %s", record)
            if name in WRITE_TOOLS:
                log.info("TOOL_WRITE %s", record)
            return
        self.blocks += 1
        log.warning("GUARD_BLOCKED %s", record)
        event.cancel_tool = f"Blocked by policy: {reason}. Do not retry."
        if self.blocks >= MAX_BLOCKS:
            log.error("GUARD_STOPPED %s", record)
            self.stopped = True
            raise GuardStopped(reason)

    def reason_to_block(self, name: str, args: str) -> str | None:
        if name not in ALLOWED_TOOLS:
            return "tool not allowed"
        if self.calls >= MAX_CALLS:
            return "too many tool calls"
        if self.seen[args] >= MAX_SAME_CALL:
            return "same call repeated"
        if name in WRITE_TOOLS and self.writes >= MAX_WRITES:
            return "too many changes requested"
        self.calls += 1
        self.seen[args] += 1
        self.writes += name in WRITE_TOOLS
        return None
