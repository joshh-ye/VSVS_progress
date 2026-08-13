import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import OperationalError

from .database import Base, engine
from .routers import auth_routes, availability_routes, slot_routes

app = FastAPI(title="VSVS Slots", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_routes.router)
app.include_router(slot_routes.router)
app.include_router(availability_routes.router)


@app.on_event("startup")
def init_db():
    for attempt in range(30):
        try:
            Base.metadata.create_all(engine)
            return
        except OperationalError:
            time.sleep(1)
    raise RuntimeError("Database never became reachable")


@app.get("/health")
def health():
    return {"ok": True}
