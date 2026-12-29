"""Database tables and engine."""

from datetime import date, datetime
from pathlib import Path

from sqlalchemy import JSON, ForeignKey, UniqueConstraint, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Admin(Base):
    __tablename__ = "admins"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("admins.id", ondelete="CASCADE"))
    # "admin" can do everything; "kiosk" can only send camera frames until a password unlocks it.
    scope: Mapped[str] = mapped_column(default="admin")
    expires_at: Mapped[datetime]
    admin: Mapped[Admin] = relationship()


class Person(Base):
    __tablename__ = "people"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    department: Mapped[str] = mapped_column(default="")
    email: Mapped[str] = mapped_column(default="")
    badge_token: Mapped[str] = mapped_column(unique=True)
    starts_on: Mapped[date]
    # The first day this person is no longer expected. None while they are active.
    ends_on: Mapped[date | None]
    faces: Mapped[list["Face"]] = relationship(
        back_populates="person", cascade="all, delete-orphan", order_by="Face.id"
    )
    records: Mapped[list["Record"]] = relationship(
        back_populates="person", cascade="all, delete-orphan"
    )

    @property
    def active(self) -> bool:
        return self.ends_on is None


class Face(Base):
    __tablename__ = "faces"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    embedding: Mapped[bytes]
    pose: Mapped[str]
    image: Mapped[str]
    person: Mapped[Person] = relationship(back_populates="faces")


class Record(Base):
    """One person's attendance on one day."""

    __tablename__ = "records"
    __table_args__ = (UniqueConstraint("person_id", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(index=True)
    status: Mapped[str]  # present, late, absent or excused
    check_in: Mapped[datetime | None]
    check_out: Mapped[datetime | None]
    source: Mapped[str] = mapped_column(default="kiosk")  # kiosk, manual or import
    score: Mapped[float | None]
    snapshot: Mapped[str] = mapped_column(default="")
    note: Mapped[str] = mapped_column(default="")
    person: Mapped[Person] = relationship(back_populates="records")


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(index=True)
    kind: Mapped[str]  # unknown_face, liveness_failed, no_id or wrong_badge
    detail: Mapped[str]
    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"))
    snapshot: Mapped[str] = mapped_column(default="")
    reviewed: Mapped[bool] = mapped_column(default=False)
    person: Mapped[Person | None] = relationship()


class Holiday(Base):
    __tablename__ = "holidays"
    day: Mapped[date] = mapped_column(primary_key=True)
    name: Mapped[str]


class Preference(Base):
    __tablename__ = "preferences"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


def make_engine(path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 15})

    @event.listens_for(engine, "connect")
    def _configure(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")

    Base.metadata.create_all(engine)
    return engine
