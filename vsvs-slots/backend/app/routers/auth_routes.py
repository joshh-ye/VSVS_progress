import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..auth import SECRET, current_user, hash_password, make_token, verify_password
from ..database import get_db
from ..models import Role, TeacherAuthorization, User
from ..schemas import LoginIn, StudentRegisterIn, TeacherRegisterIn, TokenOut, UserOut
from ..services import google_cal, notify
from ..validation import allowed_domains_text, is_allowed_student_email

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.post("/register", response_model=TokenOut)
def register_student(body: StudentRegisterIn, db: Session = Depends(get_db)):
    """Student sign-up. Always creates a *student* account — there is no
    public way to pick another role."""
    email = body.email.lower()
    if not is_allowed_student_email(email):
        raise HTTPException(422, f"Please use your Vanderbilt email address ({allowed_domains_text()}).")
    if body.password != body.confirm_password:
        raise HTTPException(422, "Passwords do not match.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with that email already exists. Try logging in.")
    user = User(
        name=body.name.strip(),
        email=email,
        password_hash=hash_password(body.password),
        role=Role.student,
        willing_to_be_team_leader=body.willing_to_be_team_leader,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    notify.dispatch([notify.welcome(user)])
    return TokenOut(token=make_token(user.id), user=UserOut.model_validate(user))


@router.post("/teacher/register", response_model=TokenOut)
def register_teacher(body: TeacherRegisterIn, db: Session = Depends(get_db)):
    """Teacher activation. Requires a control-issued passcode matching the
    email; enforced here, not just in the UI."""
    email = body.email.lower()
    if body.password != body.confirm_password:
        raise HTTPException(422, "Passwords do not match.")
    auth = db.query(TeacherAuthorization).filter(TeacherAuthorization.email == email).first()
    if not auth or not auth.active or not verify_password(body.passcode.strip(), auth.passcode_hash):
        raise HTTPException(403, "That email and passcode don't match an authorized teacher. Contact VSVS.")
    if auth.activated_user_id is not None:
        raise HTTPException(409, "This teacher account is already activated. Try logging in.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with that email already exists. Try logging in.")
    user = User(
        name=body.name.strip() or auth.name,
        email=email,
        password_hash=hash_password(body.password),
        role=Role.teacher,
    )
    db.add(user)
    db.flush()
    auth.activated_user_id = user.id
    db.commit()
    db.refresh(user)
    return TokenOut(token=make_token(user.id), user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password.")
    return TokenOut(token=make_token(user.id), user=UserOut.model_validate(user))


# ---------------------------------------------------------------------------
# Google Calendar connection (OAuth). A logged-in student clicks "Connect
# Google Calendar"; we send them to Google's consent screen with a signed
# state naming their user id, and the callback stores the refresh token on
# that user. It never creates accounts, so the Vanderbilt-email rule holds.
# ---------------------------------------------------------------------------


def _sign_state(user_id: int) -> str:
    nonce = secrets.token_hex(8)
    payload = f"{user_id}.{nonce}"
    sig = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verify_state(state: str) -> int:
    try:
        user_id, nonce, sig = state.split(".")
    except ValueError:
        raise HTTPException(400, "Bad OAuth state")
    expected = hmac.new(SECRET.encode(), f"{user_id}.{nonce}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected) or not user_id.isdigit():
        raise HTTPException(400, "Bad OAuth state")
    return int(user_id)


@router.get("/google/status")
def google_status():
    return {"configured": google_cal.configured()}


@router.get("/google/connect")
def google_connect(user: User = Depends(current_user)):
    """Returns the Google consent-screen URL for the frontend to open."""
    if not google_cal.configured():
        raise HTTPException(
            503,
            "Google Calendar connection isn't set up on this server yet. "
            "You can upload a calendar file (.ics) instead.",
        )
    if user.role != Role.student:
        raise HTTPException(403, "Only students connect a calendar.")
    return {"auth_url": google_cal.auth_url(_sign_state(user.id))}


@router.get("/google/callback")
def google_callback(code: str, state: str, db: Session = Depends(get_db)):
    user_id = _verify_state(state)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(400, "Unknown user")
    tokens = google_cal.exchange_code(code)
    if tokens.get("refresh_token"):
        user.google_refresh_token = tokens["refresh_token"]
    user.google_access_token = tokens.get("access_token")
    user.google_token_expiry = datetime.utcnow() + timedelta(seconds=tokens.get("expires_in", 3600))
    db.commit()
    return RedirectResponse(f"{google_cal.FRONTEND_URL}/#google=connected")
