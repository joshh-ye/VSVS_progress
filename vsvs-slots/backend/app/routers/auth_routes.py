import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..auth import SECRET, current_user, hash_password, make_token, verify_password
from ..database import get_db
from ..models import Role, User
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut
from ..services import google_cal

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


def _sign_state(role: str) -> str:
    nonce = secrets.token_hex(8)
    sig = hmac.new(SECRET.encode(), f"{role}.{nonce}".encode(), hashlib.sha256).hexdigest()
    return f"{role}.{nonce}.{sig}"


def _verify_state(state: str) -> str:
    try:
        role, nonce, sig = state.split(".")
    except ValueError:
        raise HTTPException(400, "Bad OAuth state")
    expected = hmac.new(SECRET.encode(), f"{role}.{nonce}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected) or role not in ("teacher", "volunteer"):
        raise HTTPException(400, "Bad OAuth state")
    return role


@router.get("/google/login")
def google_login(role: str = "volunteer"):
    """Returns the Google consent-screen URL for the frontend to redirect to."""
    if not google_cal.configured():
        raise HTTPException(
            503,
            "Google OAuth is not configured. Set GOOGLE_CLIENT_ID / "
            "GOOGLE_CLIENT_SECRET (see README) or use email sign-in.",
        )
    if role not in ("teacher", "volunteer"):
        raise HTTPException(422, "role must be teacher or volunteer")
    return {"auth_url": google_cal.auth_url(_sign_state(role))}


@router.get("/google/callback")
def google_callback(code: str, state: str, db: Session = Depends(get_db)):
    role = _verify_state(state)
    tokens = google_cal.exchange_code(code)
    claims = google_cal.id_token_claims(tokens["id_token"])
    email = claims["email"]
    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(
            name=claims.get("name", email.split("@")[0]),
            email=email,
            password_hash=hash_password(secrets.token_hex(16)),
            role=Role(role),
        )
        db.add(user)
    if tokens.get("refresh_token"):
        user.google_refresh_token = tokens["refresh_token"]
    user.google_access_token = tokens.get("access_token")
    user.google_token_expiry = datetime.utcnow() + timedelta(
        seconds=tokens.get("expires_in", 3600)
    )
    db.commit()
    db.refresh(user)
    return RedirectResponse(f"{google_cal.FRONTEND_URL}/#token={make_token(user.id)}")


@router.post("/register", response_model=TokenOut)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(409, "Email already registered")
    user = User(
        name=body.name,
        email=body.email,
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenOut(token=make_token(user.id), user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Bad email or password")
    return TokenOut(token=make_token(user.id), user=UserOut.model_validate(user))
