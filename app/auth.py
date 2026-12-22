import os
import secrets
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import jwt
from app import accounts
from app.errors import ApiError, ErrorCode

ROLE_USER = "user"
ROLE_ADMIN = "admin"


@dataclass(frozen=True)
class User:
    id: str
    name: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN


USERS = {
    "user-a": User(id="user-a", name="Demo User A", role=ROLE_USER),
    "user-b": User(id="user-b", name="Demo User B", role=ROLE_USER),
    "admin": User(id="admin", name="Administrator", role=ROLE_ADMIN),
}

TOKENS = {
    "user-a-token": "user-a",
    "user-b-token": "user-b",
    "admin-token": "admin",
}

_WWW_AUTH = {"WWW-Authenticate": "Bearer"}


bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Enter the JWT access token returned by /auth/login.",
)


async def get_current_user(
    request: Request,
    _credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> User:
    """FastAPI dependency: answers *who is making the request?* or raises 401."""
    authorization = request.headers.get("authorization")
    if authorization is None or not authorization.strip():
        raise ApiError(
            401,
            ErrorCode.UNAUTHORIZED,
            "Authentication required. Send the header 'Authorization: Bearer <token>'.",
            headers=_WWW_AUTH,
        )

    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise ApiError(
            401,
            ErrorCode.INVALID_TOKEN,
            "The Authorization header must have the format 'Bearer <token>'.",
            headers=_WWW_AUTH,
        )

    if os.getenv("FOOD_LIVE_MODE") == "true" or getattr(request.app.state, 'account_pool', None) is not None:
        watchdog = os.getenv('WATCHDOG_TOKEN', '')
        if request.url.path == '/api/v1/monitoring' and watchdog and secrets.compare_digest(watchdog, parts[1]):
            return User('watchdog', 'Monitoring service', ROLE_ADMIN)
        try:
            claims = accounts.decode(parts[1])
        except jwt.InvalidTokenError:
            raise ApiError(401, ErrorCode.INVALID_TOKEN, 'The access token is invalid or has expired.', headers=_WWW_AUTH)
        row = await accounts.query(request.app.state.account_pool, 'SELECT * FROM accounts WHERE id=$1', claims['sub'])
        if row is None or not row.get('is_active', True):
            raise ApiError(401, ErrorCode.INVALID_TOKEN, 'Account is unavailable or has been suspended.', headers=_WWW_AUTH)
        return User(row['id'], row['name'], row['role'])
    user_id = TOKENS.get(parts[1])
    if user_id is None:
        raise ApiError(401, ErrorCode.INVALID_TOKEN, "The access token is invalid or has expired.", headers=_WWW_AUTH)
    return USERS[user_id]


def can_access(user: User, meal: dict) -> bool:
    """Answers *is this user allowed to touch this meal?* Admins can touch everything."""
    return user.is_admin or meal["ownerId"] == user.id