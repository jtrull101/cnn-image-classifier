"""An in-memory stand-in for Keycloak's token endpoint and admin API, for role-manager tests."""

import json
import threading
from dataclasses import dataclass, field

import httpx

ISSUER = "https://auth.test/realms/apps"
ADMIN = "https://auth.test/admin/realms/apps"
API_UUID = "api-uuid"
ROLES = ("classifier-user", "classifier-creator", "classifier-admin")
TOKEN_LIFETIME = 300
ROLE_MANAGER_ENV = {
    "IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID": "cnn-image-classifier-roles",
    "IMG_CLASSIFIER_ROLE_MANAGER_SECRET": "s3",
}


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        """Start at zero."""
        self.now = 0.0

    def __call__(self) -> float:
        """The current time."""
        return self.now


@dataclass
class FakeKeycloak:
    """Users and their roles of the API client; records every request."""

    users: dict[str, dict[str, object]] = field(default_factory=dict)
    held: dict[str, set[str]] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)
    token_status: int = 200
    fail_with: int | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, user_id: str, username: str, *roles: str, email: str | None = None) -> None:
        """A user holding ``roles``."""
        self.users[user_id] = {"id": user_id, "username": username, "email": email}
        self.held[user_id] = set(roles)

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one request as Keycloak would."""
        with self.lock:
            self.requests.append(request)
        if self.fail_with is not None:
            return httpx.Response(self.fail_with)
        url = str(request.url.copy_with(query=None))
        if url == ISSUER + "/protocol/openid-connect/token":
            body = {"access_token": "tok", "expires_in": TOKEN_LIFETIME}
            return httpx.Response(self.token_status, json=body)
        assert request.headers["Authorization"] == "Bearer tok"
        path = url.removeprefix(ADMIN)
        changes_roles = "/role-mappings/" in path and not path.endswith("/composite")
        assert request.method in ({"POST", "DELETE"} if changes_roles else {"GET"}), request
        if path == "/clients":
            assert request.url.params["clientId"] == "cnn-image-classifier"
            return httpx.Response(200, json=[{"id": API_UUID, "clientId": "cnn-image-classifier"}])
        if path == "/users":
            return self._users(request)
        if path.startswith(f"/clients/{API_UUID}/roles/"):
            name = path.rsplit("/", 1)[1]
            if name not in ROLES:
                return httpx.Response(404)
            return httpx.Response(200, json={"id": f"id-{name}", "name": name})
        parts = path.split("/")
        user_id = parts[2]
        if user_id not in self.users:
            return httpx.Response(404)
        if path.endswith("/composite"):
            return httpx.Response(200, json=[{"name": name} for name in sorted(self.held[user_id])])
        names = {role["name"] for role in json.loads(request.content)}
        with self.lock:
            if request.method == "POST":
                self.held[user_id] |= names
            else:
                self.held[user_id] -= names
        return httpx.Response(204)

    def _users(self, request: httpx.Request) -> httpx.Response:
        """A page of users, filtered by search."""
        search = request.url.params.get("search", "")
        first = int(request.url.params["first"])
        count = int(request.url.params["max"])
        found = [u for u in self.users.values() if search in str(u["username"])]
        return httpx.Response(200, json=found[first : first + count])
