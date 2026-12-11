"""A local MCP server behind a minimal OAuth sign-in, for tests.

It implements just enough of the flow an MCP client follows: the 401 that
points at the protected-resource document, server metadata, dynamic client
registration, an authorize page that approves at once, and a token endpoint
(authorization code with PKCE presence, and refresh). Not a real
authorization server.
"""

import contextlib
import secrets
import socket
import threading
import time

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Mount, Route


class OAuthServer:
    def __init__(self, access_lifetime: int = 3600):
        self.access_lifetime = access_lifetime
        self.codes: dict[str, str] = {}
        self.access: set[str] = set()
        self.refresh: set[str] = set()
        self.registrations = 0
        self.refreshes = 0
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.url = self.base + "/mcp"

    def _app(self):
        mcp = FastMCP("guarded", stateless_http=True, json_response=True)

        @mcp.tool()
        def whoami() -> str:
            """Say that the caller is signed in."""
            return "signed in"

        inner = mcp.streamable_http_app()

        async def guarded(scope, receive, send):
            if scope["type"] == "http":
                auth = dict(scope["headers"]).get(b"authorization", b"").decode()
                if auth.removeprefix("Bearer ") not in self.access:
                    r = JSONResponse({"error": "invalid_token"}, status_code=401, headers={
                        "WWW-Authenticate": 'Bearer resource_metadata="'
                        f'{self.base}/.well-known/oauth-protected-resource"'})
                    return await r(scope, receive, send)
            return await inner(scope, receive, send)

        async def resource(_):
            return JSONResponse({"resource": self.url, "authorization_servers": [self.base]})

        async def metadata(_):
            return JSONResponse({
                "issuer": self.base, "authorization_endpoint": self.base + "/authorize",
                "token_endpoint": self.base + "/token",
                "registration_endpoint": self.base + "/register",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"]})

        async def register(request):
            self.registrations += 1
            body = await request.json()
            return JSONResponse({**body, "client_id": "client-" + secrets.token_hex(4),
                                 "client_id_issued_at": int(time.time())}, status_code=201)

        async def authorize(request):
            q = request.query_params
            if not q.get("code_challenge"):
                return JSONResponse({"error": "pkce required"}, status_code=400)
            code = secrets.token_hex(8)
            self.codes[code] = q["client_id"]
            return RedirectResponse(f"{q['redirect_uri']}?code={code}&state={q.get('state', '')}")

        def _issue():
            a, r = secrets.token_hex(8), secrets.token_hex(8)
            self.access.add(a)
            self.refresh.add(r)
            return JSONResponse({"access_token": a, "token_type": "Bearer",
                                 "expires_in": self.access_lifetime, "refresh_token": r})

        async def token(request):
            form = await request.form()
            if form.get("grant_type") == "authorization_code" and \
                    self.codes.pop(form.get("code", ""), None) and form.get("code_verifier"):
                return _issue()
            if form.get("grant_type") == "refresh_token" and form.get("refresh_token") in self.refresh:
                self.refreshes += 1
                self.refresh.discard(form["refresh_token"])
                return _issue()
            return JSONResponse({"error": "invalid_grant"}, status_code=400)

        return Starlette(
            routes=[Route("/.well-known/oauth-protected-resource", resource),
                    Route("/.well-known/oauth-protected-resource/mcp", resource),
                    Route("/.well-known/oauth-authorization-server", metadata),
                    Route("/register", register, methods=["POST"]),
                    Route("/authorize", authorize), Route("/token", token, methods=["POST"]),
                    Mount("/", app=guarded)],
            lifespan=lambda app: mcp.session_manager.run())

    @contextlib.contextmanager
    def running(self):
        server = uvicorn.Server(uvicorn.Config(self._app(), host="127.0.0.1", port=self.port,
                                               log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.time() + 10
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        try:
            yield self
        finally:
            server.should_exit = True
            thread.join(5)
