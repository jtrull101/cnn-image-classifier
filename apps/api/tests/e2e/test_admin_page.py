"""E2E tests for the admin page (/admin-ui): listing users and granting or revoking roles."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPMethod, HTTPStatus
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import Page, Request, Route, expect

pytestmark = [pytest.mark.e2e, pytest.mark.serial]

_USERS_ROUTE = "**/api/v1/admin/users?*"
_ROLE_ROUTE = "**/api/v1/admin/users/*/roles/*"
_CREATOR = "classifier-creator"
_ADMIN = "classifier-admin"
_ALICE_ID = "7b0c5b8e-2f7d-4f55-9d1a-1f0b6c0e0a01"
_BOB_ID = "7b0c5b8e-2f7d-4f55-9d1a-1f0b6c0e0a02"
_CAROL_ID = "7b0c5b8e-2f7d-4f55-9d1a-1f0b6c0e0a03"
_NEXT_CURSOR = "page-2"


def _user(user_id: str, username: str, roles: list[str]) -> dict[str, object]:
    """One entry of the users page as the API returns it."""
    return {
        "id": user_id,
        "username": username,
        "email": f"{username}@example.test",
        "roles": roles,
    }


def _users_page(
    users: list[dict[str, object]], next_cursor: str | None = None
) -> dict[str, object]:
    """A users page as the API returns it."""
    return {
        "users": users,
        "manageable_roles": [_CREATOR, _ADMIN],
        "default_role": "classifier-user",
        "next_cursor": next_cursor,
    }


_FIRST_PAGE = _users_page(
    [_user(_ALICE_ID, "alice", [_ADMIN]), _user(_BOB_ID, "bob", [])], next_cursor=_NEXT_CURSOR
)
_SECOND_PAGE = _users_page([_user(_CAROL_ID, "carol", [_CREATOR])])


@dataclass
class _AdminApi:
    """A stub of the admin API that records what the page asked for."""

    role_status: int = HTTPStatus.NO_CONTENT
    role_problem: str = ""
    queries: list[dict[str, list[str]]] = field(default_factory=list)
    role_calls: list[tuple[str, str]] = field(default_factory=list)

    def users(self, route: Route, request: Request) -> None:
        """Answer the first or the second page, by cursor."""
        query = parse_qs(urlparse(request.url).query)
        self.queries.append(query)
        body = _SECOND_PAGE if query.get("cursor") == [_NEXT_CURSOR] else _FIRST_PAGE
        route.fulfill(status=HTTPStatus.OK, content_type="application/json", body=json.dumps(body))

    def role(self, route: Route, request: Request) -> None:
        """Answer a grant or revoke with the configured status."""
        self.role_calls.append((request.method, urlparse(request.url).path))
        if self.role_status == HTTPStatus.NO_CONTENT:
            route.fulfill(status=HTTPStatus.NO_CONTENT)
            return
        route.fulfill(
            status=self.role_status,
            content_type="application/problem+json",
            body=json.dumps({"detail": self.role_problem}),
        )


def _open(page: Page, live_server_url: str, api: _AdminApi) -> None:
    """Open the admin page with the stubbed admin API."""
    page.route(_USERS_ROUTE, api.users)
    page.route(_ROLE_ROUTE, api.role)
    page.goto(f"{live_server_url}/admin-ui")
    expect(page.get_by_role("cell", name="alice", exact=True)).to_be_visible()


def _switch(page: Page, role: str, username: str):
    """The switch for ``role`` in ``username``'s row."""
    return page.get_by_role("checkbox", name=f"{role} for {username}")


def test_users_are_listed_with_the_roles_they_hold(page: Page, live_server_url: str) -> None:
    """Each manageable role is a column, and its switches show who holds it."""
    _open(page, live_server_url, _AdminApi())
    expect(page.get_by_role("columnheader", name=_CREATOR)).to_be_visible()
    expect(page.get_by_role("columnheader", name=_ADMIN)).to_be_visible()
    expect(page.get_by_text("classifier-user", exact=True)).to_be_visible()
    expect(_switch(page, _ADMIN, "alice")).to_be_checked()
    expect(_switch(page, _CREATOR, "alice")).not_to_be_checked()
    expect(_switch(page, _ADMIN, "bob")).not_to_be_checked()


@pytest.mark.parametrize(
    ("role", "username", "user_id", "method", "toast"),
    [
        pytest.param(_CREATOR, "bob", _BOB_ID, HTTPMethod.PUT, "Granted", id="grant-creator"),
        pytest.param(_ADMIN, "alice", _ALICE_ID, HTTPMethod.DELETE, "Revoked", id="revoke-admin"),
    ],
)
def test_flipping_a_switch_grants_or_revokes_the_role(
    page: Page,
    live_server_url: str,
    role: str,
    username: str,
    user_id: str,
    method: HTTPMethod,
    toast: str,
) -> None:
    """A switch sends one grant or revoke for that user and role, and says so."""
    api = _AdminApi()
    _open(page, live_server_url, api)
    switch = _switch(page, role, username)
    was_checked = switch.is_checked()
    switch.click()
    expect(page.get_by_text(f"{toast} {role} for {username}")).to_be_visible()
    assert api.role_calls == [(method, f"/api/v1/admin/users/{user_id}/roles/{role}")]
    expect(switch).to_be_checked(checked=not was_checked)


@pytest.mark.parametrize(
    ("status", "detail"),
    [
        pytest.param(
            HTTPStatus.CONFLICT, "You cannot remove your own admin role", id="self-demotion"
        ),
        pytest.param(HTTPStatus.BAD_GATEWAY, "Keycloak refused the role manager", id="refused"),
        pytest.param(HTTPStatus.SERVICE_UNAVAILABLE, "Keycloak is unavailable", id="keycloak-down"),
    ],
)
def test_a_refused_change_flips_the_switch_back(
    page: Page, live_server_url: str, status: int, detail: str
) -> None:
    """When the server refuses, the switch returns to what the user holds and the reason shows."""
    _open(page, live_server_url, _AdminApi(role_status=status, role_problem=detail))
    switch = _switch(page, _ADMIN, "alice")
    switch.click()
    expect(page.get_by_text(detail)).to_be_visible()
    expect(switch).to_be_checked()


def test_more_appends_the_next_page(page: Page, live_server_url: str) -> None:
    """More asks for the next cursor and keeps the users already shown."""
    api = _AdminApi()
    _open(page, live_server_url, api)
    page.get_by_role("button", name="More").click()
    expect(page.get_by_role("cell", name="carol", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="alice", exact=True)).to_be_visible()
    expect(_switch(page, _CREATOR, "carol")).to_be_checked()
    expect(page.get_by_role("button", name="More")).to_be_hidden()
    assert api.queries[-1]["cursor"] == [_NEXT_CURSOR]


def test_search_asks_for_matching_users(page: Page, live_server_url: str) -> None:
    """The search box's text goes to the API as the search."""
    api = _AdminApi()
    _open(page, live_server_url, api)
    page.get_by_label("Search users by name or email").fill("bob")
    with page.expect_request(_USERS_ROUTE) as searched:
        page.get_by_role("button", name="Search").click()
    assert parse_qs(urlparse(searched.value.url).query)["search"] == ["bob"]


def test_no_matches_says_so(page: Page, live_server_url: str) -> None:
    """An empty page shows that no users matched."""
    page.route(
        _USERS_ROUTE,
        lambda route: route.fulfill(
            status=HTTPStatus.OK, content_type="application/json", body=json.dumps(_users_page([]))
        ),
    )
    page.goto(f"{live_server_url}/admin-ui")
    expect(page.get_by_text("No users found")).to_be_visible()


def _problem(status: int, detail: str) -> Callable[[Route], None]:
    """A route handler answering ``status`` with a problem."""
    return lambda route: route.fulfill(
        status=status, content_type="application/problem+json", body=json.dumps({"detail": detail})
    )


@pytest.mark.parametrize(
    ("status", "detail", "shown"),
    [
        pytest.param(
            HTTPStatus.FORBIDDEN,
            "Your roles do not allow this",
            "You need the classifier-admin role to manage users.",
            id="not-an-admin",
        ),
        pytest.param(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "Keycloak is unavailable",
            "Keycloak is unavailable",
            id="keycloak-down",
        ),
        pytest.param(
            HTTPStatus.BAD_GATEWAY,
            "Keycloak refused the role manager",
            "Keycloak refused the role manager",
            id="refused",
        ),
    ],
)
def test_a_refused_list_explains_why(
    page: Page, live_server_url: str, status: int, detail: str, shown: str
) -> None:
    """When listing fails the page shows why instead of an empty table."""
    page.route(_USERS_ROUTE, _problem(status, detail))
    page.goto(f"{live_server_url}/admin-ui")
    expect(page.get_by_role("alert")).to_have_text(shown)
    expect(page.get_by_role("table")).to_be_hidden()


def test_unreachable_server_is_reported(page: Page, live_server_url: str) -> None:
    """A network failure shows that the server could not be reached."""
    page.route(_USERS_ROUTE, lambda route: route.abort())
    page.goto(f"{live_server_url}/admin-ui")
    expect(page.get_by_role("alert")).to_have_text("Could not reach the server")


def test_without_a_role_manager_the_page_says_it_is_not_configured(
    page: Page, live_server_url: str
) -> None:
    """The real server, with no role manager configured, explains that on the page."""
    page.goto(f"{live_server_url}/admin-ui")
    expect(page.get_by_role("alert")).to_have_text("Role management is not configured")
