"""Attendance rules: what each person's day looks like, and how records change."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from attendance.db import Holiday, Person, Record
from attendance.preferences import Preferences

STATUSES = ("present", "late", "absent", "excused")


@dataclass
class DayCell:
    """One person on one day.

    status is a recorded status, or "waiting" (today, not here yet), "off" (nobody is expected)
    or "" (before they joined, after they left, or in the future).
    """

    status: str
    record: Record | None = None


def days_between(start: date, end: date) -> list[date]:
    return [start + timedelta(days=n) for n in range((end - start).days + 1)]


def expected(person: Person, day: date) -> bool:
    return person.starts_on <= day and (person.ends_on is None or day < person.ends_on)


def late_after(day: date, prefs: Preferences) -> datetime:
    return datetime.combine(day, prefs.work_start) + timedelta(minutes=prefs.grace_minutes)


def status_at(moment: datetime, prefs: Preferences, workday: bool) -> str:
    return "late" if workday and moment > late_after(moment.date(), prefs) else "present"


class Roll:
    """Everyone's days over a date range, loaded with two queries."""

    def __init__(
        self,
        db: Session,
        prefs: Preferences,
        start: date,
        end: date,
        now: datetime,
        department: str | None = None,
        person_id: int | None = None,
    ):
        self.days = days_between(start, end)
        self.now = now
        self.prefs = prefs
        self.holidays = {
            h.day: h.name
            for h in db.scalars(select(Holiday).where(Holiday.day.between(start, end)))
        }
        in_range = select(Record.person_id).where(Record.day.between(start, end))
        people = select(Person).where(
            or_(
                (Person.starts_on <= end) & (Person.ends_on.is_(None) | (Person.ends_on > start)),
                Person.id.in_(in_range),
            )
        )
        if department:
            people = people.where(Person.department == department)
        if person_id:
            people = people.where(Person.id == person_id)
        self.people = sorted(db.scalars(people), key=lambda p: p.name.casefold())
        self._records = {
            (r.person_id, r.day): r
            for r in db.scalars(select(Record).where(Record.day.between(start, end)))
        }

    def is_workday(self, day: date) -> bool:
        return day.weekday() in self.prefs.workdays and day not in self.holidays

    def cell(self, person: Person, day: date) -> DayCell:
        record = self._records.get((person.id, day))
        if record:
            return DayCell(record.status, record)
        if not expected(person, day):
            return DayCell("")
        if not self.is_workday(day):
            return DayCell("off")
        today = self.now.date()
        if day > today:
            return DayCell("")
        if day == today and self.now.time() < self.prefs.work_end:
            return DayCell("waiting")
        return DayCell("absent")


def tally(statuses: Iterable[str]) -> dict:
    counts = dict.fromkeys(STATUSES, 0)
    for status in statuses:
        if status in counts:
            counts[status] += 1
    came = counts["present"] + counts["late"]
    due = came + counts["absent"]
    return {**counts, "rate": round(came / due, 4) if due else None}


def hours_worked(record: Record | None) -> float:
    if not record or not record.check_in or not record.check_out:
        return 0.0
    return (record.check_out - record.check_in).total_seconds() / 3600


@dataclass
class Stamp:
    action: str  # "in", "out" or "already"
    record: Record


def stamp(
    db: Session, person: Person, now: datetime, score: float, snapshot: str, prefs: Preferences
) -> Stamp:
    """Writes down that the door check accepted this person."""
    day = now.date()
    record = db.scalar(select(Record).where(Record.person_id == person.id, Record.day == day))
    if record and record.check_in:
        last = max(record.check_in, record.check_out or record.check_in)
        if now - last < timedelta(minutes=prefs.checkout_after_minutes):
            return Stamp("already", record)
        record.check_out = now
        db.commit()
        return Stamp("out", record)

    workday = day.weekday() in prefs.workdays and db.get(Holiday, day) is None
    if record is None:
        record = Record(person_id=person.id, day=day)
        db.add(record)
    record.check_in = now
    record.status = status_at(now, prefs, workday)
    record.source = "kiosk"
    record.score = round(score, 3)
    record.snapshot = snapshot
    db.commit()
    return Stamp("in", record)
