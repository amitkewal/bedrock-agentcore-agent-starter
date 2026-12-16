import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "agent"))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_mcp(port: int, env: dict) -> subprocess.Popen:
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "mcp_server/server.py")], env={**os.environ, "PORT": str(port), **env}
    )
    for _ in range(100):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health").status_code == 200:
                return proc
        except httpx.TransportError:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("MCP server did not start")


# The agent module reads its settings on import, so they are set before any test imports it.
_PORT = free_port()
os.environ.update(
    LOCAL_DEV="1", MCP_URL=f"http://127.0.0.1:{_PORT}/mcp", MODEL_ID="test-model", AWS_REGION="us-east-1",
    AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test",
)


@pytest.fixture(scope="session")
def local_mcp():
    proc = start_mcp(_PORT, {"LOCAL_DEV": "1"})
    yield
    proc.kill()
