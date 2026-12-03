"""HTTP Basic + HttpOnly Session Cookie authentication and RBAC dependencies."""

from __future__ import annotations

from collections.abc import Callable
from secrets import compare_digest
from typing import Any, Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .config import Settings

SESSION_COOKIE_NAME = "zweb_session"


def make_basic_auth(settings: Settings) -> Callable[..., bool]:
    security = HTTPBasic(auto_error=False, realm="zweb")
    username = settings.username.encode("utf-8")
    password = settings.password.encode("utf-8")

    def authenticate(
        credentials: Optional[HTTPBasicCredentials] = Depends(security),
    ) -> bool:
        if not username:
            return True
        if credentials is not None:
            user_matches = compare_digest(username, credentials.username.encode("utf-8"))
            password_matches = compare_digest(password, credentials.password.encode("utf-8"))
            if user_matches and password_matches:
                return True
        raise HTTPException(401, detail="need auth", headers={"WWW-Authenticate": "Basic realm=zweb"})

    return authenticate


def make_auth_deps(
    settings: Settings,
    auth_service: Any,
) -> tuple[Callable[..., dict[str, Any]], Callable[..., dict[str, Any]], Callable[..., Optional[dict[str, Any]]]]:
    """Build (require_user, require_admin, optional_user) dependencies.

    Compatibility order:
    1. Valid HTTP Basic Auth (when ZWEB_USER is set) -> implicit admin.
    2. Valid `zweb_session` cookie -> persisted DB user & role.
    3. If ZWEB_USER is explicitly configured -> 401 Basic challenge (legacy compatibility).
    4. If auth_mode == 'none' or users table is empty -> implicit local admin.
    5. Otherwise -> 401 JSON (web login modal/page handles sign-in cleanly).
    """
    security = HTTPBasic(auto_error=False, realm="zweb")
    basic_user = settings.username.encode("utf-8")
    basic_pass = settings.password.encode("utf-8")

    def resolve_user(
        request: Request,
        credentials: Optional[HTTPBasicCredentials] = Depends(security),
    ) -> Optional[dict[str, Any]]:
        if basic_user and credentials is not None:
            u_ok = compare_digest(basic_user, credentials.username.encode("utf-8"))
            p_ok = compare_digest(basic_pass, credentials.password.encode("utf-8"))
            if u_ok and p_ok:
                return {
                    "id": "__basic__",
                    "username": settings.username,
                    "role": "admin",
                    "enabled": True,
                    "prefs": auth_service.get_prefs("__basic__"),
                    "implicit": True,
                }

        token = request.cookies.get(SESSION_COOKIE_NAME) or ""
        if token:
            user = auth_service.resolve_session(token)
            if user is not None:
                return user

        if basic_user:
            return None

        if settings.auth_mode == "none" or (settings.auth_mode == "auto" and auth_service.count_users() == 0):
            return {
                "id": "__local__",
                "username": "本地书房",
                "role": "admin",
                "enabled": True,
                "prefs": auth_service.get_prefs("__local__"),
                "implicit": True,
            }
        return None

    def require_user(
        user: Optional[dict[str, Any]] = Depends(resolve_user),
    ) -> dict[str, Any]:
        if user is not None:
            return user
        if basic_user:
            raise HTTPException(401, detail="need auth", headers={"WWW-Authenticate": "Basic realm=zweb"})
        raise HTTPException(401, detail="need login")

    def require_admin(
        user: dict[str, Any] = Depends(require_user),
    ) -> dict[str, Any]:
        if user.get("role") != "admin":
            raise HTTPException(403, detail="仅管理员可执行此操作")
        return user

    return require_user, require_admin, resolve_user
