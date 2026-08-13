import hashlib
import hmac
import os
import secrets

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .database import get_db
from .models import Role, User

SECRET = os.environ.get("APP_SECRET", "local-dev-secret")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(8)
    digest = hashlib.sha256((salt + password).encode()).hexdigest()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$", 1)
    candidate = hashlib.sha256((salt + password).encode()).hexdigest()
    return hmac.compare_digest(candidate, digest)


def make_token(user_id: int) -> str:
    sig = hmac.new(SECRET.encode(), str(user_id).encode(), hashlib.sha256).hexdigest()
    return f"{user_id}.{sig}"


def current_user(
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
) -> User:
    token = authorization.removeprefix("Bearer ").strip()
    if "." not in token:
        raise HTTPException(401, "Missing or malformed token")
    user_id_str, sig = token.split(".", 1)
    expected = hmac.new(SECRET.encode(), user_id_str.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(401, "Invalid token")
    user = db.get(User, int(user_id_str))
    if not user:
        raise HTTPException(401, "Unknown user")
    return user


def require_role(role: Role):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role != role:
            raise HTTPException(403, f"Requires {role.value} role")
        return user

    return dep
