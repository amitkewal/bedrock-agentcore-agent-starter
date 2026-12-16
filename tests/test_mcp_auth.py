"""The MCP server with authentication on, against a throwaway key pair."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import jwt
import pytest
from conftest import free_port, start_mcp
from cryptography.hazmat.primitives.asymmetric import rsa
from strands.tools.mcp import MCPClient

ISSUER, AUDIENCE, SCOPE = "https://idp.example.com", "nav-tools", "nav.read"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def mcp_url():
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
    body = json.dumps({"keys": [{**jwk, "kid": "k1", "alg": "RS256", "use": "sig"}]}).encode()

    class Jwks(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_): ...

    jwks = HTTPServer(("127.0.0.1", 0), Jwks)
    threading.Thread(target=jwks.serve_forever, daemon=True).start()
    port = free_port()
    url = f"http://127.0.0.1:{port}/mcp"
    proc = start_mcp(port, {
        "LOCAL_DEV": "", "JWT_ISSUER": ISSUER, "JWT_AUDIENCE": AUDIENCE, "REQUIRED_SCOPE": SCOPE,
        "JWKS_URL": f"http://127.0.0.1:{jwks.server_port}/", "PUBLIC_URL": url,
    })
    yield url
    proc.kill()


def token(key=KEY, **overrides):
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "user-alice", "scope": SCOPE, "exp": time.time() + 300, **overrides}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


def call(url, tok, break_id):
    with MCPClient(url=url, headers={"Authorization": f"Bearer {tok}"}) as client:
        return client.call_tool_sync("1", "get_break_details", {"break_id": break_id})


def test_user_sees_only_their_fund(mcp_url):
    assert call(mcp_url, token(), "BRK-1001")["status"] == "success"
    assert call(mcp_url, token(), "BRK-1002")["status"] == "error"
    assert call(mcp_url, token(sub="user-bob"), "BRK-1002")["status"] == "success"


def status(url, headers):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    headers = {"Accept": "application/json, text/event-stream", **headers}
    return httpx.post(url, json=body, headers=headers).status_code


def test_no_token_is_rejected(mcp_url):
    assert status(mcp_url, {}) == 401


@pytest.mark.parametrize("bad, expected", [
    ({"aud": "some-other-api"}, 401), ({"iss": "https://evil.example.com"}, 401), ({"exp": 1}, 401),
    ({"key": OTHER_KEY}, 401), ({"scope": "other"}, 403),
])
def test_bad_tokens_are_rejected(mcp_url, bad, expected):
    assert status(mcp_url, {"Authorization": f"Bearer {token(**bad)}"}) == expected
