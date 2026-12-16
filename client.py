"""Talk to the agent.   python client.py "Why did FUND-A break on 2026-12-14?"

AGENT_URL   default http://localhost:8080/invocations; use the Kong route in AWS
AGENT_TOKEN the user's access token (not needed locally)
"""
import json
import os
import sys
import uuid

import httpx


def ask(prompt: str, session_id: str | None = None):
    """Yield the agent's events. Reuse session_id to continue a conversation."""
    headers = {"X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": session_id or str(uuid.uuid4())}  # min 33 characters
    if token := os.environ.get("AGENT_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    url = os.environ.get("AGENT_URL", "http://localhost:8080/invocations")
    with httpx.stream("POST", url, json={"prompt": prompt}, headers=headers, timeout=180) as response:
        if response.is_error:
            response.read()
            raise SystemExit(f"HTTP {response.status_code}: {response.text}")
        for line in response.iter_lines():
            if line.startswith("data: "):
                yield json.loads(line[6:])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    for event in ask(sys.argv[1]):
        if event["type"] == "text":
            print(event["text"], end="", flush=True)
        else:
            print(f"\n[{json.dumps(event)}]")
