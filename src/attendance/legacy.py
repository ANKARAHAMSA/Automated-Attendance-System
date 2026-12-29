"""Brings people and attendance over from version 1 (face-reco.db and datasets/)."""

import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from attendance.api.people import new_badge_token, next_code
from attendance.db import Person, Record


@dataclass
class Imported:
    people: int = 0
    records: int = 0
    skipped: int = 0


def import_legacy(db: Session, database: Path, datasets: Path) -> Imported:
    """Safe to run twice: days already recorded are left alone. The old file is only read."""
    result = Imported()
    old = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = old.execute("SELECT name, attendancedate FROM attendance").fetchall()
    finally:
        old.close()

    days: dict[str, set[date]] = {}
    for name, day in rows:
        try:
            parsed = date.fromisoformat(str(day))
        except ValueError:
            result.skipped += 1
            continue
        name = str(name or "").strip()
        if not name or parsed in days.setdefault(name, set()):
            result.skipped += 1
            continue
        days[name].add(parsed)
    if datasets.is_dir():
        for folder in datasets.iterdir():
            if folder.is_dir():
                days.setdefault(folder.name, set())

    people = {p.name: p for p in db.scalars(select(Person))}
    number = int(next_code(db))
    for name, seen in sorted(days.items()):
        if not name:
            continue
        person = people.get(name)
        if person is None:
            person = Person(
                code=str(number),
                name=name,
                starts_on=min(seen, default=date.today()),
                badge_token=new_badge_token(),
            )
            number += 1
            db.add(person)
            db.flush()
            result.people += 1
        have = set(db.scalars(select(Record.day).where(Record.person_id == person.id)))
        for day in sorted(seen):
            if day in have:
                result.skipped += 1
                continue
            # Version 1 only kept the date, so there are no times to bring over.
            db.add(Record(person_id=person.id, day=day, status="present", source="import",
                          note="From version 1"))  # fmt: skip
            result.records += 1
    db.commit()
    return result
