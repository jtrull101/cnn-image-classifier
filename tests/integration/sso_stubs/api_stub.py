"""Stands in for the API: echoes what nginx forwarded, so tests can see the token it sent."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


PORT = 8000


class Handler(BaseHTTPRequestHandler):
    """Answers every request with the method, path and security headers it received."""

    def _echo(self) -> None:
        """Reply 200 with a JSON description of the request, after reading its body."""
        received = len(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        body = json.dumps(
            {
                "body_bytes": received,
                "method": self.command,
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "user": self.headers.get("X-Auth-Request-User"),
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        """Answer GET."""
        self._echo()

    def do_POST(self) -> None:
        """Answer POST."""
        self._echo()

    def do_PUT(self) -> None:
        """Answer PUT."""
        self._echo()

    def do_PATCH(self) -> None:
        """Answer PATCH."""
        self._echo()

    def do_DELETE(self) -> None:
        """Answer DELETE."""
        self._echo()

    def log_message(self, format: str, *args: object) -> None:
        """Keep the container log quiet."""
        del format, args


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(json.dumps({"ready": PORT}), flush=True)
    server.serve_forever()
