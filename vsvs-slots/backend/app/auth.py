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


def user_id_from_token(token: str) -> int | None:
    if "." not in token:
        return None
    user_id_str, sig = token.split(".", 1)
    expected = hmac.new(SECRET.encode(), user_id_str.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected) or not user_id_str.isdigit():
        return None
    return int(user_id_str)


def current_user(
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
) -> User:
    token = authorization.removeprefix("Bearer ").strip()
    uid = user_id_from_token(token)
    if uid is None:
        raise HTTPException(401, "Please sign in again.")
    user = db.get(User, uid)
    if not user:
        raise HTTPException(401, "Please sign in again.")
    return user


ROLE_LABEL = {Role.student: "student", Role.teacher: "teacher", Role.control: "control"}


def require_role(*roles: Role):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            allowed = " or ".join(ROLE_LABEL[r] for r in roles)
            raise HTTPException(403, f"This action requires a {allowed} account.")
        return user

    return dep
