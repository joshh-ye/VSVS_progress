"""Idempotent schema upgrade run before `create_all` on every startup.

There is no Alembic in this project (local-only Postgres volume), so this
brings an existing dev database from the previous "slots" schema up to the
current one without requiring `docker compose down -v`. Every step checks
before it acts, so running it on a fresh or already-migrated database is a
no-op. Fresh databases are then fully created by `Base.metadata.create_all`.
"""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def _enum_values(conn, type_name: str) -> list[str] | None:
    rows = conn.execute(
        text(
            "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
            "WHERE t.typname = :n ORDER BY e.enumsortorder"
        ),
        {"n": type_name},
    ).fetchall()
    return [r[0] for r in rows] or None


def upgrade(engine: Engine) -> list[str]:
    done: list[str] = []
    # Enum changes can't run inside a transaction that also uses the value,
    # so use autocommit for the whole upgrade.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        insp = inspect(conn)
        tables = set(insp.get_table_names())

        # 1. Role enum: volunteer → student, add control.
        roles = _enum_values(conn, "role")
        if roles is not None:
            if "volunteer" in roles and "student" not in roles:
                conn.execute(text("ALTER TYPE role RENAME VALUE 'volunteer' TO 'student'"))
                done.append("role: volunteer→student")
            if "control" not in roles:
                conn.execute(text("ALTER TYPE role ADD VALUE IF NOT EXISTS 'control'"))
                done.append("role: +control")

        # 2. Availability source enum: add ics.
        sources = _enum_values(conn, "availabilitysource")
        if sources is not None and "ics" not in sources:
            conn.execute(text("ALTER TYPE availabilitysource ADD VALUE IF NOT EXISTS 'ics'"))
            done.append("availabilitysource: +ics")

        # 3. New user columns.
        if "users" in tables:
            cols = {c["name"] for c in insp.get_columns("users")}
            adds = {
                "created_at": "TIMESTAMP DEFAULT NOW()",
                "willing_to_be_team_leader": "BOOLEAN NOT NULL DEFAULT FALSE",
                "calendar_updated_at": "TIMESTAMP",
                "calendar_source": "availabilitysource",
                "availability_confirmed_at": "TIMESTAMP",
                "low_priority": "BOOLEAN NOT NULL DEFAULT FALSE",
            }
            for name, ddl in adds.items():
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {name} {ddl}"))
                    done.append(f"users: +{name}")

        # 4. Busy blocks gained a title.
        if "busy_blocks" in tables:
            cols = {c["name"] for c in insp.get_columns("busy_blocks")}
            if "title" not in cols:
                conn.execute(
                    text("ALTER TABLE busy_blocks ADD COLUMN IF NOT EXISTS title VARCHAR(200) NOT NULL DEFAULT ''")
                )
                done.append("busy_blocks: +title")

        # 5. Class sections gained candidate-day fields.
        if "class_sections" in tables:
            cols = {c["name"] for c in insp.get_columns("class_sections")}
            adds = {
                "is_candidate": "BOOLEAN NOT NULL DEFAULT FALSE",
                "candidate_group": "VARCHAR(64)",
                "candidate_rank": "INTEGER",
                "excluded": "BOOLEAN NOT NULL DEFAULT FALSE",
                "excluded_reason": "VARCHAR(40)",
            }
            for name, ddl in adds.items():
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE class_sections ADD COLUMN IF NOT EXISTS {name} {ddl}"))
                    done.append(f"class_sections: +{name}")
            if "candidate_group" not in cols:
                conn.execute(
                    text("CREATE INDEX IF NOT EXISTS ix_class_sections_candidate_group ON class_sections (candidate_group)")
                )

        # 6. The old `slots`/`signups` tables are superseded by
        #    class_sections/section_signups. They only ever held local demo
        #    data (see README "Test accounts"), so drop them once.
        if "class_sections" not in tables and ("slots" in tables or "signups" in tables):
            conn.execute(text("DROP TABLE IF EXISTS signups CASCADE"))
            conn.execute(text("DROP TABLE IF EXISTS slots CASCADE"))
            conn.execute(text("DROP TYPE IF EXISTS signupstatus"))
            done.append("dropped legacy slots/signups")
    return done
