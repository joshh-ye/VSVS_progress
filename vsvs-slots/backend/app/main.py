import asyncio
import logging
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import OperationalError

from . import migrate, seed
from .database import Base, SessionLocal, engine
from .routers import auth_routes, availability_routes, control_routes, section_routes, student_routes
from .services.candidates import find_resolvable_groups, resolve_candidate_group

CANDIDATE_RESOLVE_CHECK_HOURS = 6
CANDIDATE_RESOLVE_WITHIN_DAYS = 6

log = logging.getLogger("vsvs")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="VSVS Volunteer Scheduling", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_routes.router)
app.include_router(section_routes.router)
app.include_router(availability_routes.router)
app.include_router(student_routes.router)
app.include_router(control_routes.router)


@app.on_event("startup")
def init_db():
    for attempt in range(30):
        try:
            changes = migrate.upgrade(engine)
            Base.metadata.create_all(engine)
            break
        except OperationalError:
            time.sleep(1)
    else:
        raise RuntimeError("Database never became reachable")
    if changes:
        log.info("schema upgraded: %s", ", ".join(changes))
    with SessionLocal() as db:
        seed.ensure_control(db)
        if seed.seed_demo(db):
            log.info("seeded demo data")
    asyncio.create_task(_candidate_resolver_loop())


async def _candidate_resolver_loop():
    """Auto-resolves candidate-day classrooms as their date approaches, so no
    human has to pick a winner — see services/candidates.py."""
    while True:
        try:
            with SessionLocal() as db:
                for group in find_resolvable_groups(db, CANDIDATE_RESOLVE_WITHIN_DAYS):
                    winner = resolve_candidate_group(db, group)
                    if winner:
                        log.info("candidate group %s resolved to %s %s", group, winner.day, winner.name)
        except Exception:
            log.exception("candidate resolver loop failed; will retry next cycle")
        await asyncio.sleep(CANDIDATE_RESOLVE_CHECK_HOURS * 3600)


@app.get("/health")
def health():
    return {"ok": True}
