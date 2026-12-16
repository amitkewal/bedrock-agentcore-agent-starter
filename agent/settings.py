"""All configuration comes from environment variables set by Terraform."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    model_id: str            # ARN of the Application Inference Profile
    region: str
    mcp_url: str
    oauth_provider: str      # AgentCore Identity credential provider (OBO token exchange)
    mcp_scope: str
    mcp_audience: str
    memory_id: str           # empty = no memory (local runs)
    guardrail_id: str
    guardrail_version: str
    local_dev: bool          # True = no JWT, no token exchange. Never set this in AWS.
    max_turns: int = 8
    max_tokens: int = 150_000  # input + output for one user message
    timeout_seconds: int = 120
    max_prompt_chars: int = 8000

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        local = env.get("LOCAL_DEV", "") == "1"

        def need(name: str) -> str:
            value = env.get(name, "")
            if not value and not local:
                raise RuntimeError(f"Missing required environment variable: {name}")
            return value

        return cls(
            model_id=need("MODEL_ID"),
            region=env.get("AWS_REGION", "us-east-1"),
            mcp_url=env.get("MCP_URL", "") or ("http://localhost:8000/mcp" if local else need("MCP_URL")),
            oauth_provider=need("OAUTH_PROVIDER"),
            mcp_scope=need("MCP_SCOPE"),
            mcp_audience=need("MCP_AUDIENCE"),
            memory_id=need("MEMORY_ID"),
            guardrail_id=need("GUARDRAIL_ID"),
            guardrail_version=need("GUARDRAIL_VERSION"),
            local_dev=local,
        )
