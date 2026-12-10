"""Web authentication, first-admin setup, reader preferences, and admin user management routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

if __package__ == "routers":
    from core.auth import SESSION_COOKIE_NAME
else:
    from ..core.auth import SESSION_COOKIE_NAME


class LoginReq(BaseModel):
    username: str
    password: str
    portal: str = "reader"


class ProfileUpdateReq(BaseModel):
    searchHistory: Optional[list[str]] = Field(default=None, max_length=50)
    readingGoal: Optional[dict[str, Any]] = None


class CreateUserReq(BaseModel):
    username: str
    password: str
    role: str = "user"


class UpdateUserReq(BaseModel):
    enabled: Optional[bool] = None
    role: Optional[str] = None
    password: Optional[str] = None


class ChangePasswordReq(BaseModel):
    oldPassword: str
    newPassword: str


class ReaderPrefsReq(BaseModel):
    theme: Optional[str] = None
    font: Optional[str] = None
    fontSize: Optional[int] = None
    lineHeight: Optional[float] = None
    width: Optional[str] = None
    layout: Optional[str] = None
    pageAnim: Optional[str] = None
    letterSpacing: Optional[float] = None
    justify: Optional[bool] = None
    autoNight: Optional[bool] = None
    readerPreset: Optional[str] = None
    readerAppearance: Optional[str] = None


def _is_https(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    return proto.startswith("https")


def _set_session_cookie(response: Response, request: Request, token: str, max_age: int) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )


def make_router(
    require_user: Callable[..., dict[str, Any]],
    require_admin: Callable[..., dict[str, Any]],
    optional_user: Callable[..., Optional[dict[str, Any]]],
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/auth/me")
    async def auth_me(request: Request, user: Optional[dict[str, Any]] = Depends(optional_user)):
        auth_svc = request.app.state.auth
        settings = request.app.state.settings
        user_count = auth_svc.count_users()
        return {
            "ok": True,
            "authenticated": user is not None,
            "hasAccounts": user_count > 0,
            "needsSetup": user_count == 0 and settings.auth_mode == "session",
            "authMode": settings.auth_mode,
            "user": user,
        }

    @router.post("/api/auth/setup")
    async def auth_setup(req: LoginReq, request: Request, response: Response):
        auth_svc = request.app.state.auth
        settings = request.app.state.settings
        # Legacy HTTP Basic deployments must never allow anonymous first-admin claim via the web setup route
        if settings.username:
            raise HTTPException(403, "当前部署已启用 HTTP Basic 认证，禁止通过网页初始化管理员")
        user = auth_svc.setup_first_admin(req.username, req.password)
        token, max_age = auth_svc.create_session(user["id"], request.headers.get("user-agent", ""))
        _set_session_cookie(response, request, token, max_age)
        redirect_to = "/books" if req.portal == "reader" and user.get("role") != "admin" else "/"
        return {"ok": True, "user": user, "redirectTo": redirect_to}

    @router.post("/api/auth/login")
    async def auth_login(req: LoginReq, request: Request, response: Response):
        auth_svc = request.app.state.auth
        client_ip = (request.client.host if request.client else "") or ""
        user = auth_svc.login(req.username, req.password, portal=req.portal, client_ip=client_ip)
        token, max_age = auth_svc.create_session(user["id"], request.headers.get("user-agent", ""))
        _set_session_cookie(response, request, token, max_age)
        redirect_to = "/books" if req.portal == "reader" and user.get("role") != "admin" else "/"
        return {"ok": True, "user": user, "redirectTo": redirect_to}

    @router.post("/api/auth/logout")
    async def auth_logout(request: Request, response: Response):
        token = request.cookies.get(SESSION_COOKIE_NAME) or ""
        if token:
            request.app.state.auth.revoke_session(token)
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return {"ok": True}

    @router.post("/api/auth/password")
    async def auth_change_password(
        req: ChangePasswordReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        keep_token = request.cookies.get(SESSION_COOKIE_NAME) or ""
        request.app.state.auth.change_own_password(
            user["id"], req.oldPassword, req.newPassword, keep_token=keep_token,
        )
        return {"ok": True}

    @router.get("/api/auth/prefs")
    async def auth_get_prefs(request: Request, user: dict[str, Any] = Depends(require_user)):
        return {"ok": True, "prefs": request.app.state.auth.get_prefs(user["id"])}

    @router.post("/api/auth/prefs")
    async def auth_set_prefs(
        req: ReaderPrefsReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        prefs = request.app.state.auth.update_prefs(user["id"], req.model_dump(exclude_none=True))
        return {"ok": True, "prefs": prefs}

    @router.get("/api/auth/profile")
    async def auth_get_profile(request: Request, user: dict[str, Any] = Depends(require_user)):
        return {"ok": True, **request.app.state.auth.get_user_profile(user["id"])}

    @router.put("/api/auth/profile")
    async def auth_update_profile(
        req: ProfileUpdateReq,
        request: Request,
        user: dict[str, Any] = Depends(require_user),
    ):
        updated = request.app.state.auth.update_user_profile(
            user["id"],
            search_history=req.searchHistory,
            reading_goal=req.readingGoal,
        )
        return {"ok": True, **updated}

    @router.get("/api/auth/users")
    async def admin_list_users(request: Request, _admin: dict[str, Any] = Depends(require_admin)):
        return {"ok": True, "users": request.app.state.auth.list_users()}

    @router.post("/api/auth/users")
    async def admin_create_user(
        req: CreateUserReq,
        request: Request,
        _admin: dict[str, Any] = Depends(require_admin),
    ):
        created = request.app.state.auth.create_user(req.username, req.password, role=req.role)
        return {"ok": True, "user": created}

    @router.post("/api/auth/users/{user_id}")
    async def admin_update_user(
        user_id: str,
        req: UpdateUserReq,
        request: Request,
        admin: dict[str, Any] = Depends(require_admin),
    ):
        updated = request.app.state.auth.update_user(
            user_id,
            actor_id=admin["id"],
            enabled=req.enabled,
            role=req.role,
            new_password=req.password,
        )
        return {"ok": True, "user": updated}

    @router.delete("/api/auth/users/{user_id}")
    async def admin_delete_user(
        user_id: str,
        request: Request,
        admin: dict[str, Any] = Depends(require_admin),
    ):
        return request.app.state.auth.delete_user(user_id, actor_id=admin["id"])

    return router
