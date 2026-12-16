"""AgentCore Runtime entrypoint.

Runtime V2 snapshots this process once and restores it for every session, so:
  - module level  = reusable and identical for everyone (config, prompt, model client)
  - inside invoke = anything about a user, a token, the time or a random value
"""
import asyncio
import logging
import uuid
from pathlib import Path

from bedrock_agentcore import BedrockAgentCoreApp
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig, RetrievalConfig
from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager
from strands import Agent
from strands.models import BedrockModel, CacheConfig
from strands.tools.mcp import MCPClient

import tool_lock
from guard import ALLOWED_TOOLS, GuardStopped, ToolGuard
from identity import AccessDenied, actor_id, caller_id, tool_token
from settings import Settings

# Own handler and level: alarms read these lines, so no other library's logging setup may hide them.
log = logging.getLogger("nav_agent")
log.setLevel(logging.INFO)
log.addHandler(logging.StreamHandler())
log.propagate = False

settings = Settings.from_env()
SYSTEM_PROMPT = (Path(__file__).parent / "prompt.md").read_text()


def build_model(s: Settings) -> BedrockModel:
    options = {}
    if s.guardrail_id:
        options = {"guardrail_id": s.guardrail_id, "guardrail_version": s.guardrail_version}
    return BedrockModel(
        model_id=s.model_id or None,
        region_name=s.region,
        max_tokens=2000,
        # "anthropic" because an inference profile ARN hides the model name from auto-detection.
        cache_config=CacheConfig(strategy="anthropic"),
        **options,
    )


app = BedrockAgentCoreApp()
model = build_model(settings)
_session_owner: str | None = None  # one microVM serves one session, so one owner


def claim_session(user: str) -> None:
    """Stop a second user from joining a session by guessing its ID."""
    global _session_owner
    if _session_owner is None:
        _session_owner = user
    if _session_owner != user:
        raise AccessDenied("Session belongs to another user")


def build_memory(user: str, session_id: str) -> AgentCoreMemorySessionManager | None:
    if not settings.memory_id:
        return None
    return AgentCoreMemorySessionManager(
        AgentCoreMemoryConfig(
            memory_id=settings.memory_id,
            actor_id=actor_id(user),
            session_id=session_id,
            retrieval_config={"/preferences/{actorId}/": RetrievalConfig(top_k=3, relevance_score=0.5)},
            async_mode=True,
        ),
        region_name=settings.region,
    )


async def run_turn(prompt: str, user: str, session_id: str, ref: str):
    headers = {} if settings.local_dev else {"Authorization": f"Bearer {await tool_token(settings)}"}
    mcp = MCPClient(
        url=settings.mcp_url,
        headers=headers,
        startup_timeout=15,
        tool_filters={"allowed": ALLOWED_TOOLS},
    )
    with mcp:
        tools = mcp.list_tools_sync()
        tool_lock.verify(tools)
        guard = ToolGuard(actor_id(user), session_id, ref)
        agent = Agent(
            model=model,
            system_prompt=SYSTEM_PROMPT,
            tools=tools,
            hooks=[guard],
            session_manager=build_memory(user, session_id),
            callback_handler=None,
            trace_attributes={"session.id": session_id, "user.id": actor_id(user)},
        )
        limits = {"turns": settings.max_turns, "total_tokens": settings.max_tokens}
        try:
            async for event in agent.stream_async(prompt, limits=limits):
                if "data" in event:
                    yield {"type": "text", "text": event["data"]}
                elif event.get("message", {}).get("role") == "assistant":
                    for block in event["message"]["content"]:
                        if "toolUse" in block:
                            yield {"type": "tool", "name": block["toolUse"]["name"]}
                elif "result" in event:
                    usage = event["result"].metrics.accumulated_usage
                    yield {
                        "type": "done",
                        "stop_reason": event["result"].stop_reason,
                        "input_tokens": usage["inputTokens"],
                        "output_tokens": usage["outputTokens"],
                    }
        except Exception as exc:
            if guard.stopped:
                raise GuardStopped from exc
            raise


@app.entrypoint
async def invoke(payload: dict, context):
    """Streams server-sent events: text*, tool*, then exactly one of done or error."""
    ref = uuid.uuid4().hex[:12]
    try:
        prompt = payload.get("prompt") if isinstance(payload, dict) else None
        if not isinstance(prompt, str) or not 0 < len(prompt.strip()) <= settings.max_prompt_chars:
            yield {"type": "error", "code": "bad_request", "ref": ref}
            return
        user = caller_id(context.request_headers, settings)
        claim_session(user)
        async with asyncio.timeout(settings.timeout_seconds):
            async for event in run_turn(prompt, user, context.session_id or uuid.uuid4().hex, ref):
                yield event
    except AccessDenied:
        log.warning("access denied ref=%s", ref)
        yield {"type": "error", "code": "access_denied", "ref": ref}
    except GuardStopped:
        yield {"type": "error", "code": "stopped_by_guard", "ref": ref}  # already logged by the guard
    except tool_lock.ToolChanged as exc:
        log.error("TOOLS_CHANGED ref=%s %s", ref, exc)
        yield {"type": "error", "code": "tools_changed", "ref": ref}
    except TimeoutError:
        log.error("TURN_FAILED timeout ref=%s", ref)
        yield {"type": "error", "code": "timeout", "ref": ref}
    except Exception:
        # Details go to CloudWatch. The caller only gets a reference to quote.
        log.exception("TURN_FAILED ref=%s", ref)
        yield {"type": "error", "code": "internal", "ref": ref}


if __name__ == "__main__":
    app.run()
