"""Insert a single student directly into the DB, bypassing the Vanderbilt
email-domain check (which only applies to /auth/register). Useful for
testing features against an account outside the student email domain,
e.g. the "remind students who haven't signed up" email flow.

    docker compose exec backend python -m app.add_demo_student

Re-running is a no-op if the email already exists.
"""

from .auth import hash_password
from .database import SessionLocal
from .models import Role, User

EMAIL = "floridianboat@gmail.com"
NAME = "Floridian Boat"
PASSWORD = "vsvs1234"


def main():
    db = SessionLocal()
    if db.query(User).filter(User.email == EMAIL).first():
        print(f"already exists: {EMAIL}")
        return
    user = User(
        name=NAME,
        email=EMAIL,
        password_hash=hash_password(PASSWORD),
        role=Role.student,
        willing_to_be_team_leader=False,
    )
    db.add(user)
    db.commit()
    print(f"created student {NAME} <{EMAIL}> (password: {PASSWORD})")


if __name__ == "__main__":
    main()
