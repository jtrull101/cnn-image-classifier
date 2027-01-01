"""Router for the admin page: who uses the classifier, and granting or revoking their roles.

Everyone who signs in holds the user role (the realm gives it by default), so only the creator and
admin roles are handed out here, through Keycloak's admin API as the role-manager client.
"""

import os
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from img_classifier_api.auth import load_oidc_settings, require_admin
from img_classifier_api.pagination import InvalidCursorError, decode_cursor, encode_cursor
from img_classifier_api.problem import ProblemError
from img_classifier_api.role_manager import (
    RoleManager,
    RoleManagerRefused,
    RoleManagerSettings,
    RoleManagerUnavailable,
    UnknownUser,
    load_role_manager_settings,
)
from img_classifier_api.schemas import error_response

_MAX_SEARCH_LENGTH = 100
_MAX_USERS_PAGE = 50
_DEFAULT_USERS_PAGE = 20
_NOT_CONFIGURED = "role-management-not-configured"
_UNAVAILABLE = "identity-provider-unavailable"
_REFUSED = "role-manager-refused"
_SELF_DEMOTION = "cannot-remove-own-admin-role"

router = APIRouter(prefix="/admin")

_ROLE_RESPONSES: dict[int | str, dict[str, object]] = {
    404: error_response("No such user, or a role this page does not hand out"),
    409: error_response("An admin cannot remove their own admin role"),
    502: error_response("Keycloak refused the role manager: its secret or permissions are wrong"),
    503: error_response("Role management is not configured, or Keycloak is unavailable"),
}


class AdminUser(BaseModel):
    """A user and which of the classifier's roles they hold."""

    id: str
    username: str
    email: str | None
    roles: list[str]


class AdminUsersResponse(BaseModel):
    """One page of users, the roles this page hands out, and the role everyone holds."""

    users: list[AdminUser]
    next_cursor: str | None
    manageable_roles: list[str]
    default_role: str


@lru_cache(maxsize=1)
def _manager_for(settings: RoleManagerSettings) -> RoleManager:
    """One role manager (and token cache) per configuration."""
    return RoleManager(settings)


def role_manager() -> RoleManager:
    """The role manager for the current settings; 503 when none is configured."""
    settings = load_role_manager_settings(os.environ, load_oidc_settings(os.environ))
    if settings is None:
        raise ProblemError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Role management is not configured",
            code=_NOT_CONFIGURED,
        )
    return _manager_for(settings)


_Manager = Annotated[RoleManager, Depends(role_manager)]
_Caller = Annotated[str | None, Depends(require_admin)]


def _keycloak_failure(error: Exception) -> ProblemError:
    """The problem to answer with when Keycloak failed or refused."""
    if isinstance(error, RoleManagerRefused):
        return ProblemError(
            status.HTTP_502_BAD_GATEWAY, "Keycloak refused the role manager", code=_REFUSED
        )
    return ProblemError(
        status.HTTP_503_SERVICE_UNAVAILABLE, "Keycloak is unavailable", code=_UNAVAILABLE
    )


@router.get("/users", response_model=AdminUsersResponse, responses=_ROLE_RESPONSES)
async def list_users(
    _caller: _Caller,
    manager: _Manager,
    search: Annotated[str, Query(max_length=_MAX_SEARCH_LENGTH, description="Name or email")] = "",
    limit: Annotated[int, Query(ge=1, le=_MAX_USERS_PAGE, description="Users per page")] = (
        _DEFAULT_USERS_PAGE
    ),
    cursor: Annotated[str | None, Query(description="`next_cursor` of the previous page")] = None,
) -> AdminUsersResponse:
    """List users matching ``search`` with the classifier roles each holds.

    The cursor holds a position in Keycloak's username order, so a user registering meanwhile
    can shift a page by one.
    """
    try:
        first = int(decode_cursor(cursor, 1)[0]) if cursor else 0
    except (InvalidCursorError, ValueError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "cursor is not valid") from None
    if first < 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "cursor is not valid")
    try:
        # One more than a page, to know whether another page follows without a second call.
        users = await run_in_threadpool(manager.list_users, search, first, limit + 1)
    except (RoleManagerRefused, RoleManagerUnavailable) as error:
        raise _keycloak_failure(error) from None
    return AdminUsersResponse(
        users=[
            AdminUser(id=u.id, username=u.username, email=u.email, roles=list(u.roles))
            for u in users[:limit]
        ],
        next_cursor=encode_cursor(str(first + limit)) if len(users) > limit else None,
        manageable_roles=list(manager.settings.managed_roles),
        default_role=manager.settings.default_role,
    )


async def _set_role(manager: RoleManager, user_id: UUID, role: str, *, granted: bool) -> None:
    """Grant or revoke ``role``; 404 for a role this page doesn't hand out or an unknown user."""
    if role not in manager.settings.managed_roles:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{role} is not handed out here")
    try:
        await run_in_threadpool(manager.set_role, str(user_id), role, granted=granted)
    except UnknownUser:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such user") from None
    except (RoleManagerRefused, RoleManagerUnavailable) as error:
        raise _keycloak_failure(error) from None


@router.put(
    "/users/{user_id}/roles/{role}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=_ROLE_RESPONSES,
)
async def grant_role(user_id: UUID, role: str, _caller: _Caller, manager: _Manager) -> None:
    """Grant ``role`` to the user; granting a role they hold already changes nothing."""
    await _set_role(manager, user_id, role, granted=True)


@router.delete(
    "/users/{user_id}/roles/{role}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=_ROLE_RESPONSES,
)
async def revoke_role(user_id: UUID, role: str, caller: _Caller, manager: _Manager) -> None:
    """Revoke ``role``; an admin can't remove their own admin role, so one admin always remains."""
    if role == manager.settings.admin_role and caller == str(user_id):
        raise ProblemError(
            status.HTTP_409_CONFLICT,
            "You cannot remove your own admin role",
            code=_SELF_DEMOTION,
        )
    await _set_role(manager, user_id, role, granted=False)
