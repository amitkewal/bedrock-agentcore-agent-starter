"""Who is calling, and how the agent calls tools on that person's behalf."""
import base64
import hashlib
import json

from bedrock_agentcore.identity.auth import requires_access_token

from settings import Settings


class AccessDenied(Exception):
    pass


def caller_id(headers: dict | None, settings: Settings) -> str:
    """Return the `sub` claim of the caller's JWT.

    AgentCore Runtime has already verified signature, issuer, audience and expiry
    (see `custom_jwt_authorizer` in infra/runtime.tf) before this code runs, so we only
    read the claim here. Do not reuse this function outside AgentCore Runtime.
    """
    if settings.local_dev:
        return "local-dev"
    try:
        token = (headers or {})["Authorization"].split(" ", 1)[1]
        body = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return claims["sub"]
    except (KeyError, IndexError, ValueError) as exc:
        raise AccessDenied("No usable user token") from exc


def actor_id(sub: str) -> str:
    """Memory key for a user: stable, safe characters only, no personal data."""
    return hashlib.sha256(sub.encode()).hexdigest()[:32]


async def tool_token(settings: Settings) -> str:
    """Swap the user's token for one that is only valid for the MCP server (RFC 8693).

    Never forward the original user token to a tool server.
    """

    @requires_access_token(
        provider_name=settings.oauth_provider,
        scopes=[settings.mcp_scope],
        audiences=[settings.mcp_audience],
        auth_flow="ON_BEHALF_OF_TOKEN_EXCHANGE",
    )
    async def _exchange(*, access_token: str) -> str:
        return access_token

    return await _exchange()
