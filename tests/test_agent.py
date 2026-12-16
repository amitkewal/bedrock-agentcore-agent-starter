"""Runs the real agent loop, HTTP server and MCP server. Only the model is scripted."""
import base64
import dataclasses
import json

import pytest
from starlette.testclient import TestClient
from strands.models import Model

import app as agent_app
import identity


class ScriptedModel(Model):
    """Replays tool calls in order, then answers with the last tool result."""

    def __init__(self, calls):
        self.calls, self.seen_tools, self.step = calls, None, 0

    def update_config(self, **_): ...
    def get_config(self): return {}
    async def structured_output(self, *_, **__): yield {}

    async def stream(self, messages, tool_specs=None, system_prompt=None, **_):
        self.seen_tools = [t["name"] for t in tool_specs or []]
        yield {"messageStart": {"role": "assistant"}}
        if self.step < len(self.calls):
            name, args = self.calls[self.step]
            self.step += 1
            yield {"contentBlockStart": {"start": {"toolUse": {"name": name, "toolUseId": f"t{self.step}"}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(args)}}}}
            reason = "tool_use"
        else:
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": "RESULT " + json.dumps(messages[-1]["content"])}}}
            reason = "end_turn"
        yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": reason}}
        yield {"metadata": {"usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2}, "metrics": {"latencyMs": 1}}}


@pytest.fixture(autouse=True)
def fresh_session(monkeypatch):
    monkeypatch.setattr(agent_app, "_session_owner", None)


def ask(monkeypatch, calls, prompt="Why did FUND-A break?"):
    model = ScriptedModel(calls)
    monkeypatch.setattr(agent_app, "model", model)
    response = TestClient(agent_app.app).post(
        "/invocations", json={"prompt": prompt},
        headers={"X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": "s" * 33},
    )
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    return model, events


def text(events):
    return "".join(e["text"] for e in events if e["type"] == "text")


def test_ping():
    assert TestClient(agent_app.app).get("/ping").status_code == 200


def test_answer_uses_tool_data(local_mcp, monkeypatch):
    model, events = ask(monkeypatch, [("get_break_details", {"break_id": "BRK-1001"})])
    assert [e["name"] for e in events if e["type"] == "tool"] == ["get_break_details"]
    assert "12500" in text(events)
    assert events[-1]["type"] == "done"
    assert sorted(model.seen_tools) == sorted(agent_app.ALLOWED_TOOLS)


def test_other_funds_are_refused(local_mcp, monkeypatch):
    _, events = ask(monkeypatch, [("get_break_details", {"break_id": "BRK-1002"})])
    assert "not entitled" in text(events) and "830.1" not in text(events)


def test_proposal_is_never_posted(local_mcp, monkeypatch):
    _, events = ask(monkeypatch, [("propose_adjustment", {"break_id": "BRK-1001", "amount": 12500, "reason": "price"})])
    assert "PENDING_APPROVAL" in text(events)


def test_turn_limit(local_mcp, monkeypatch):
    _, events = ask(monkeypatch, [("get_break_details", {"break_id": f"BRK-{i}"}) for i in range(50)])
    assert events[-1]["stop_reason"] == "limit_turns"
    assert sum(e["type"] == "tool" for e in events) == agent_app.settings.max_turns


@pytest.mark.parametrize("prompt", ["", "   ", "x" * 8001, None, 5])
def test_bad_prompt(monkeypatch, prompt):
    _, events = ask(monkeypatch, [], prompt)
    assert [e["code"] for e in events] == ["bad_request"]


def test_errors_do_not_leak(monkeypatch):
    def boom(*_):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(agent_app, "run_turn", boom)
    _, events = ask(monkeypatch, [])
    assert events[0]["code"] == "internal" and "secret" not in json.dumps(events)


def test_second_user_cannot_join_session():
    agent_app.claim_session("alice")
    agent_app.claim_session("alice")
    with pytest.raises(identity.AccessDenied):
        agent_app.claim_session("bob")


def test_caller_id():
    prod = dataclasses.replace(agent_app.settings, local_dev=False)
    body = base64.urlsafe_b64encode(b'{"sub":"user-alice"}').decode().rstrip("=")
    assert identity.caller_id({"Authorization": f"Bearer h.{body}.s"}, prod) == "user-alice"
    for bad in (None, {}, {"Authorization": "x"}, {"Authorization": "Bearer a.b"}, {"Authorization": "Bearer h.e30.s"}):
        with pytest.raises(identity.AccessDenied):
            identity.caller_id(bad, prod)


def test_real_model_and_memory_config_build(monkeypatch):
    prod = dataclasses.replace(agent_app.settings, guardrail_id="g", guardrail_version="1")
    assert agent_app.build_model(prod).get_config()["guardrail_id"] == "g"


def test_settings_fail_fast_outside_local_dev(monkeypatch):
    monkeypatch.delenv("LOCAL_DEV")
    with pytest.raises(RuntimeError, match="OAUTH_PROVIDER"):
        agent_app.Settings.from_env()
