"""Multi-user authentication, PBKDF2 password hashing, session tokens, and reader preferences."""

from __future__ import annotations

from contextlib import closing
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from typing import Any, Optional
import uuid

from fastapi import HTTPException

if __package__ == "services":
    from core.config import Settings
    from db.connection import Database
    from db.repositories import KvRepo
else:
    from ..core.config import Settings
    from ..db.connection import Database
    from ..db.repositories import KvRepo

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{2,32}$")
_PBKDF2_ITERS = 260_000
_DEFAULT_READER_PREFS: dict[str, Any] = {
    "theme": "obsidian",
    "font": "serif",
    "fontSize": 18,
    "lineHeight": 1.8,
    "width": "medium",
    "layout": "paginated",
    "pageAnim": "slide",
    "letterSpacing": 0.0,
    "justify": True,
    "autoNight": False,
}


def hash_password(password: str) -> str:
    raw = str(password or "")
    if len(raw) < 4:
        raise HTTPException(400, "密码长度至少 4 位")
    if len(raw) > 128:
        raise HTTPException(400, "密码过长")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), salt, _PBKDF2_ITERS)
    return f"pbkdf2_sha256${_PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iters_s, salt_hex, dk_hex = str(stored or "").split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iters_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", str(password or "").encode("utf-8"), salt, iters)
    return hmac.compare_digest(actual, expected)


def _hash_token(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def _clean_username(raw: str) -> str:
    name = (raw or "").strip()
    if not _USERNAME_RE.fullmatch(name):
        raise HTTPException(400, "用户名需为 2–32 位字母、数字、点、下划线或短横线")
    return name


def _normalize_prefs(raw: Any) -> dict[str, Any]:
    out = dict(_DEFAULT_READER_PREFS)
    if not isinstance(raw, dict):
        return out
    if raw.get("theme") in ("obsidian", "paper", "mist", "pine"):
        out["theme"] = raw["theme"]
    if raw.get("font") in ("serif", "sans"):
        out["font"] = raw["font"]
    if raw.get("width") in ("narrow", "medium", "wide"):
        out["width"] = raw["width"]
    if raw.get("layout") in ("paginated", "scroll"):
        out["layout"] = raw["layout"]
    if raw.get("pageAnim") in ("slide", "curl", "none"):
        out["pageAnim"] = raw["pageAnim"]
    if "justify" in raw:
        out["justify"] = bool(raw["justify"])
    if "autoNight" in raw:
        out["autoNight"] = bool(raw["autoNight"])
    try:
        fs = int(raw.get("fontSize", out["fontSize"]))
        out["fontSize"] = max(14, min(26, fs))
    except (TypeError, ValueError):
        pass
    try:
        lh = float(raw.get("lineHeight", out["lineHeight"]))
        out["lineHeight"] = round(max(1.4, min(2.3, lh)), 2)
    except (TypeError, ValueError):
        pass
    try:
        ls = float(raw.get("letterSpacing", out["letterSpacing"]))
        out["letterSpacing"] = round(max(0.0, min(2.0, ls)), 2)
    except (TypeError, ValueError):
        pass
    return out


class AuthService:
    """Manage local SQLite user accounts, HttpOnly session tokens, and synced reader preferences."""

    def __init__(self, settings: Settings, db: Database):
        self._settings = settings
        self._db = db
        self._kv = KvRepo(db)

    def ensure_env_admin(self) -> None:
        """Optionally seed the first admin from ZWEB_ADMIN_USER / ZWEB_ADMIN_PASS on empty DB."""
        if not self._settings.admin_username or not self._settings.admin_password:
            return
        if self.count_users() > 0:
            return
        try:
            self.create_user(self._settings.admin_username, self._settings.admin_password, role="admin")
        except HTTPException:
            pass

    def count_users(self) -> int:
        with closing(self._db.connect()) as conn:
            row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
        return int(row[0]) if row else 0

    def _row_to_public(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            prefs = _normalize_prefs(json.loads(row["prefs_json"]))
        except Exception:
            prefs = dict(_DEFAULT_READER_PREFS)
        return {
            "id": str(row["id"]),
            "username": str(row["username"]),
            "role": str(row["role"]),
            "enabled": bool(row["enabled"]),
            "prefs": prefs,
            "createdAt": float(row["created_at"]),
        }

    def get_user(self, user_id: str) -> Optional[dict[str, Any]]:
        with closing(self._db.connect()) as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._row_to_public(row) if row is not None else None

    def list_users(self) -> list[dict[str, Any]]:
        with closing(self._db.connect()) as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY created_at ASC").fetchall()
        return [self._row_to_public(r) for r in rows]

    def create_user(self, username: str, password: str, *, role: str = "user") -> dict[str, Any]:
        uname = _clean_username(username)
        clean_role = "admin" if role == "admin" else "user"
        pw_hash = hash_password(password)
        now = time.time()
        uid = "u" + uuid.uuid4().hex[:12]
        prefs_str = json.dumps(_DEFAULT_READER_PREFS, separators=(",", ":"))
        try:
            with self._db.transaction() as conn:
                conn.execute(
                    "INSERT INTO users (id, username, password_hash, role, enabled, prefs_json, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 1, ?, ?, ?)",
                    (uid, uname, pw_hash, clean_role, prefs_str, now, now),
                )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, f"用户名 {uname} 已存在") from exc
        return {
            "id": uid,
            "username": uname,
            "role": clean_role,
            "enabled": True,
            "prefs": dict(_DEFAULT_READER_PREFS),
            "createdAt": now,
        }

    def setup_first_admin(self, username: str, password: str) -> dict[str, Any]:
        """Atomically create the initial admin account when users table is empty."""
        uname = _clean_username(username)
        pw_hash = hash_password(password)
        now = time.time()
        uid = "u" + uuid.uuid4().hex[:12]
        prefs_str = json.dumps(_DEFAULT_READER_PREFS, separators=(",", ":"))
        with self._db.transaction() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if int(cnt) > 0:
                raise HTTPException(409, "管理员已初始化，请直接登录")
            conn.execute(
                "INSERT INTO users (id, username, password_hash, role, enabled, prefs_json, created_at, updated_at) "
                "VALUES (?, ?, ?, 'admin', 1, ?, ?, ?)",
                (uid, uname, pw_hash, prefs_str, now, now),
            )
        return {
            "id": uid,
            "username": uname,
            "role": "admin",
            "enabled": True,
            "prefs": dict(_DEFAULT_READER_PREFS),
            "createdAt": now,
        }

    def authenticate(self, username: str, password: str) -> Optional[dict[str, Any]]:
        uname = (username or "").strip()
        if not uname or not password:
            return None
        with closing(self._db.connect()) as conn:
            row = conn.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (uname,)).fetchone()
        if row is None or not row["enabled"]:
            return None
        if not verify_password(password, str(row["password_hash"])):
            return None
        return self._row_to_public(row)

    def create_session(self, user_id: str, user_agent: str = "") -> tuple[str, int]:
        token = secrets.token_urlsafe(32)
        token_hash = _hash_token(token)
        now = time.time()
        max_age = max(3600, int(self._settings.session_days) * 86400)
        expires_at = now + max_age
        ua = (user_agent or "")[:200]
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (now,))
            conn.execute(
                "INSERT INTO user_sessions (token_hash, user_id, expires_at, user_agent, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (token_hash, user_id, expires_at, ua, now),
            )
        return token, max_age

    def resolve_session(self, token: str) -> Optional[dict[str, Any]]:
        if not token:
            return None
        token_hash = _hash_token(token)
        now = time.time()
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT u.* FROM user_sessions s "
                "JOIN users u ON u.id = s.user_id "
                "WHERE s.token_hash = ? AND s.expires_at > ? AND u.enabled = 1",
                (token_hash, now),
            ).fetchone()
        return self._row_to_public(row) if row is not None else None

    def revoke_session(self, token: str) -> None:
        if not token:
            return
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM user_sessions WHERE token_hash = ?", (_hash_token(token),))

    def revoke_user_sessions(self, user_id: str, *, except_token: str = "") -> None:
        with self._db.transaction() as conn:
            if except_token:
                conn.execute(
                    "DELETE FROM user_sessions WHERE user_id = ? AND token_hash != ?",
                    (user_id, _hash_token(except_token)),
                )
            else:
                conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))

    def change_own_password(
        self, user_id: str, old_password: str, new_password: str, *, keep_token: str = ""
    ) -> None:
        if user_id.startswith("__"):
            raise HTTPException(400, "当前为免密/环境账号模式，请先创建本地管理员账号")
        with closing(self._db.connect()) as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "账号不存在")
        if not verify_password(old_password, str(row["password_hash"])):
            raise HTTPException(400, "当前密码不正确")
        new_hash = hash_password(new_password)
        now = time.time()
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                (new_hash, now, user_id),
            )
        self.revoke_user_sessions(user_id, except_token=keep_token)

    def _assert_actor_is_admin(self, conn: sqlite3.Connection, actor_id: str) -> None:
        if actor_id in ("__local__", "__basic__"):
            return
        arow = conn.execute("SELECT role, enabled FROM users WHERE id = ?", (actor_id,)).fetchone()
        if arow is None or arow["role"] != "admin" or not arow["enabled"]:
            raise HTTPException(403, "仅管理员可执行此操作")

    def update_user(
        self,
        target_id: str,
        *,
        actor_id: str,
        enabled: Optional[bool] = None,
        role: Optional[str] = None,
        new_password: Optional[str] = None,
    ) -> dict[str, Any]:
        new_pw_hash = hash_password(new_password) if (new_password is not None and str(new_password).strip()) else None
        now = time.time()
        revoke_sessions = False
        with self._db.transaction() as conn:
            self._assert_actor_is_admin(conn, actor_id)
            row = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "账号不存在")
            admin_cnt = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND enabled = 1"
            ).fetchone()[0]
            is_target_active_admin = row["role"] == "admin" and bool(row["enabled"])
            next_enabled = bool(row["enabled"]) if enabled is None else bool(enabled)
            next_role = str(row["role"]) if role is None else ("admin" if role == "admin" else "user")

            if target_id == actor_id and (not next_enabled or next_role != "admin"):
                raise HTTPException(400, "不能禁用自己或取消自己的管理员权限")
            if is_target_active_admin and (not next_enabled or next_role != "admin") and int(admin_cnt) <= 1:
                raise HTTPException(400, "系统至少需要保留 1 个启用的管理员账号")

            pw_hash = new_pw_hash if new_pw_hash is not None else str(row["password_hash"])
            conn.execute(
                "UPDATE users SET enabled = ?, role = ?, password_hash = ?, updated_at = ? WHERE id = ?",
                (1 if next_enabled else 0, next_role, pw_hash, now, target_id),
            )
            revoke_sessions = (not next_enabled) or (new_pw_hash is not None)
            if revoke_sessions:
                conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (target_id,))
        updated = self.get_user(target_id)
        assert updated is not None
        return updated

    def delete_user(self, target_id: str, *, actor_id: str) -> dict[str, Any]:
        if target_id == actor_id:
            raise HTTPException(400, "不能删除当前登录账号")
        with self._db.transaction() as conn:
            self._assert_actor_is_admin(conn, actor_id)
            row = conn.execute("SELECT role, enabled FROM users WHERE id = ?", (target_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "账号不存在")
            admin_cnt = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND enabled = 1"
            ).fetchone()[0]
            if row["role"] == "admin" and bool(row["enabled"]) and int(admin_cnt) <= 1:
                raise HTTPException(400, "不能删除最后一个管理员账号")
            conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (target_id,))
            conn.execute("DELETE FROM reading_bookmarks WHERE user_id = ?", (target_id,))
            conn.execute("DELETE FROM reading_annotations WHERE user_id = ?", (target_id,))
            conn.execute("DELETE FROM reading_progress WHERE user_id = ?", (target_id,))
            conn.execute(
                "DELETE FROM collection_books WHERE collection_id IN (SELECT id FROM user_collections WHERE user_id = ?)",
                (target_id,),
            )
            conn.execute("DELETE FROM user_collections WHERE user_id = ?", (target_id,))
            conn.execute("DELETE FROM user_bookshelf WHERE user_id = ?", (target_id,))
            conn.execute("DELETE FROM users WHERE id = ?", (target_id,))
        return {"ok": True, "deleted": target_id}

    def get_prefs(self, user_id: str) -> dict[str, Any]:
        if user_id.startswith("__"):
            return _normalize_prefs(self._kv.get(f"reader_prefs:{user_id}"))
        u = self.get_user(user_id)
        return u["prefs"] if u else dict(_DEFAULT_READER_PREFS)

    def update_prefs(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        cur = self.get_prefs(user_id)
        merged = _normalize_prefs({**cur, **(updates or {})})
        if user_id.startswith("__"):
            self._kv.set(f"reader_prefs:{user_id}", merged)
            return merged
        now = time.time()
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE users SET prefs_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(merged, separators=(",", ":")), now, user_id),
            )
        return merged
