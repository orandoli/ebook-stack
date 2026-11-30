"""HTTP Basic authentication bound to the gateway's settings."""

from collections.abc import Callable
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .config import Settings


def make_basic_auth(settings: Settings) -> Callable[..., bool]:
    security = HTTPBasic(auto_error=False, realm="zweb")
    username = settings.username.encode("utf-8")
    password = settings.password.encode("utf-8")

    def authenticate(
        credentials: Annotated[HTTPBasicCredentials | None, Depends(security)],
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
