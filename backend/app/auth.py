"""Session tokens. Role and matters are reloaded from users_seed.json, not from the client."""

from __future__ import annotations

import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import USERS_PATH, secret_key

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class User:
    username: str
    password: str
    role: str
    matters: list[str]
    display_name: str
    team: str


def load_users() -> dict[str, User]:
    raw = json.loads(USERS_PATH.read_text(encoding="utf-8"))
    users: dict[str, User] = {}
    for row in raw:
        matters = [str(item) for item in row.get("matters", [])]
        users[row["username"]] = User(
            username=row["username"],
            password=row["password"],
            role=row["role"],
            matters=matters,
            display_name=row.get("display_name") or row["username"],
            team=row.get("team") or "",
        )
    return users


USERS = load_users()


def authenticate(username: str, password: str) -> User | None:
    user = USERS.get(username.strip())
    if user is None:
        return None
    if not hmac.compare_digest(user.password, password):
        return None
    return user


def create_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.username,
        "role": user.role,
        "matters": user.matters,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=12)).timestamp()),
    }
    return jwt.encode(payload, secret_key(), algorithm="HS256")


def user_from_token(token: str) -> User:
    try:
        payload = jwt.decode(token, secret_key(), algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired session") from exc
    username = payload.get("sub")
    user = USERS.get(username)
    if user is None:
        raise HTTPException(status_code=401, detail="Unknown session")
    # The seed file is the source of truth. Claims inside the token are not.
    return user


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> User:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user_from_token(creds.credentials)
