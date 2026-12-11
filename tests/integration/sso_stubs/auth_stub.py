"""Stands in for oauth2-proxy: answers nginx's auth subrequests from a session cookie.

The cookie value names a user. Each user has the roles Keycloak would put in the token, and the
``allowed_groups`` query parameter is checked the way oauth2-proxy checks it.
"""

import json
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


ROLES = {
    "viewer": ["classifier-user"],
    "creator": ["classifier-user", "classifier-creator"],
    "outsider": ["unrelated-role"],
}
PORT = 4180


class Handler(BaseHTTPRequestHandler):
    """Implements /oauth2/auth and /oauth2/start."""

    def do_GET(self) -> None:
        """Route the two endpoints nginx uses."""
        url = urlsplit(self.path)
        if url.path == "/oauth2/start":
            self._reply(
                302,
                {
                    "Location": "https://keycloak.example/realms/any/auth",
                    "X-Seen-Redirect": self.headers.get("X-Auth-Request-Redirect", ""),
                },
            )
        elif url.path == "/oauth2/auth":
            self._authenticate(parse_qs(url.query))
        else:
            self._reply(404, {})

    def _authenticate(self, query: dict[str, list[str]]) -> None:
        """Return 401 without a session, 403 without an allowed role, 202 otherwise."""
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        session = cookie["session"].value if "session" in cookie else None
        if session not in ROLES:
            self._reply(401, {})
            return
        allowed = {role for value in query.get("allowed_groups", []) for role in value.split(",")}
        if allowed and not allowed & set(ROLES[session]):
            self._reply(403, {})
            return
        self._reply(
            202,
            {
                "X-Auth-Request-User": session,
                "X-Auth-Request-Access-Token": f"token-of-{session}",
                "Set-Cookie": f"_oauth2_proxy_0=refreshed-{session}; Path=/",
            },
        )

    def _reply(self, status: int, headers: dict[str, str]) -> None:
        """Send an empty response with the given headers."""
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        """Keep the container log quiet."""
        del format, args


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(json.dumps({"ready": PORT}), flush=True)
    server.serve_forever()
