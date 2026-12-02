import os
import ssl
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import JSON, ForeignKey, UniqueConstraint, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parent.parent
DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
if not DATABASE_URL:
    # A file on a serverless host disappears, which here would mean losing calls for help.
    if os.getenv("VERCEL"):
        raise RuntimeError("DATABASE_URL is not set. Connect a Postgres database to the Vercel project.")
    DATABASE_URL = f"sqlite:///{(ROOT / 'relief.db').as_posix()}"

SQLITE = DATABASE_URL.startswith("sqlite")

if SQLITE:
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _enforce_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

else:
    _url = make_url(DATABASE_URL)
    _local = _url.host in ("localhost", "127.0.0.1")
    # pg8000 takes TLS as an object and rejects libpq options such as ?sslmode=require.
    # No client-side pool: serverless instances freeze and the host pools connections itself.
    engine = create_engine(
        _url.set(drivername="postgresql+pg8000", query={}),
        poolclass=NullPool,
        connect_args={"ssl_context": None if _local else ssl.create_default_context(), "timeout": 10},
    )


SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as db:
        yield db


def now() -> datetime:
    """Naive UTC, which is what SQLite stores."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    id: Mapped[int] = mapped_column(primary_key=True)


def create_tables() -> None:
    with engine.begin() as connection:
        if not SQLITE:  # two cold starts must not create the tables at once
            connection.execute(text("SELECT pg_advisory_xact_lock(727002)"))
        Base.metadata.create_all(connection)


class User(Base):
    __tablename__ = "users"
    name: Mapped[str]
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    phone: Mapped[str]
    role: Mapped[str] = mapped_column(default="volunteer")
    verified: Mapped[bool] = mapped_column(default=False)
    available: Mapped[bool] = mapped_column(default=True)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    area: Mapped[str] = mapped_column(default="")
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    created_at: Mapped[datetime] = mapped_column(default=now)


class Incident(Base):
    __tablename__ = "incidents"
    title: Mapped[str]
    kind: Mapped[str]
    severity: Mapped[str]
    status: Mapped[str] = mapped_column(default="active")
    description: Mapped[str] = mapped_column(default="")
    area: Mapped[str]
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    created_at: Mapped[datetime] = mapped_column(default=now)


class HelpRequest(Base):
    __tablename__ = "help_requests"
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    phone: Mapped[str]
    category: Mapped[str]
    urgency: Mapped[str]
    people: Mapped[int]
    vulnerable: Mapped[bool] = mapped_column(default=False)
    description: Mapped[str] = mapped_column(default="")
    area: Mapped[str]
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    status: Mapped[str] = mapped_column(default="open")
    created_at: Mapped[datetime] = mapped_column(default=now)


class Task(Base):
    __tablename__ = "tasks"
    title: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    skills: Mapped[list] = mapped_column(JSON, default=list)
    needed: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(default="open")
    area: Mapped[str]
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"))
    request_id: Mapped[int | None] = mapped_column(ForeignKey("help_requests.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=now)

    incident: Mapped[Incident | None] = relationship()
    request: Mapped[HelpRequest | None] = relationship()
    assignments: Mapped[list["Assignment"]] = relationship(back_populates="task", order_by="Assignment.id")


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (UniqueConstraint("task_id", "user_id"),)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)

    task: Mapped[Task] = relationship(back_populates="assignments")
    user: Mapped[User] = relationship()


class Shelter(Base):
    __tablename__ = "shelters"
    name: Mapped[str]
    area: Mapped[str]
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    capacity: Mapped[int]
    occupancy: Mapped[int] = mapped_column(default=0)
    contact: Mapped[str] = mapped_column(default="")


class Resource(Base):
    __tablename__ = "resources"
    name: Mapped[str]
    category: Mapped[str]
    quantity: Mapped[int]
    unit: Mapped[str]
    location: Mapped[str]
    minimum: Mapped[int] = mapped_column(default=0)


class Alert(Base):
    __tablename__ = "alerts"
    title: Mapped[str]
    message: Mapped[str]
    severity: Mapped[str]
    area: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Hit(Base):
    """One counted call, kept until it expires (see ratelimit.py)."""

    __tablename__ = "rate_limit_hits"
    key: Mapped[str] = mapped_column(index=True)
    expires: Mapped[datetime] = mapped_column(index=True)


def row(obj) -> dict:
    """Columns of a model as JSON-safe values. Never includes the password hash."""
    out = {}
    for column in obj.__table__.columns:
        if column.name == "password_hash":
            continue
        value = getattr(obj, column.name)
        out[column.name] = value.isoformat() + "Z" if isinstance(value, datetime) else value
    return out
