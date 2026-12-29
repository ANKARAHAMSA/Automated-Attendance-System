"""Made-up people and three months of attendance, for looking around."""

import random
from datetime import date, datetime, timedelta

from sqlalchemy import select

from attendance import preferences
from attendance.db import Admin, Alert, Holiday, Person, Record
from attendance.rolls import status_at
from attendance.security import hash_password
from attendance.services import ALERT_WORDS, Services

DEMO_USER = "demo"
DEMO_PASSWORD = "demo-pass"  # noqa: S105

TEAMS = {
    "Teaching": [
        "Amal Haddad", "Beatriz Nunes", "Callum Reid", "Divya Menon", "Elif Kaya",
        "Farid Rahimi", "Grace Osei", "Hiro Tanaka",
    ],
    "Office": ["Ines Moreau", "Jonas Berg", "Kavya Pillai", "Liam Doyle", "Mina Park"],
    "Library": ["Nadia Petrova", "Omar Siddiqui", "Priya Nair"],
    "Grounds": ["Rafael Costa", "Sunita Rao", "Tomasz Zielinski", "Una Byrne"],
}  # fmt: skip


def fill(services: Services, now: datetime | None = None) -> None:
    now = now or datetime.now()
    with services.session() as db:
        if db.scalar(select(Admin.id)):
            return
        rng = random.Random(7)  # noqa: S311
        db.add(Admin(username=DEMO_USER, password_hash=hash_password(DEMO_PASSWORD)))
        prefs = preferences.Preferences(organisation="Northfield School")
        preferences.save(db, prefs)
        first = now.date() - timedelta(days=90)
        holiday = now.date() - timedelta(days=17)
        while holiday.weekday() > 4:
            holiday -= timedelta(days=1)
        db.add(Holiday(day=holiday, name="Founders' Day"))

        people = []
        for team, names in TEAMS.items():
            for name in names:
                people.append(
                    Person(
                        code=str(1001 + len(people)),
                        name=name,
                        department=team,
                        email=f"{name.split()[0].lower()}@example.com",
                        starts_on=first,
                        badge_token=f"demo-{len(people)}",
                    )
                )
        db.add_all(people)
        db.flush()
        for person in people:
            habit = rng.choice((-24, -18, -14, -10, 4))  # minutes from the start of the day
            skip = rng.choice((0.01, 0.03, 0.05, 0.12))
            for offset in range(91):
                day = first + timedelta(days=offset)
                if day.weekday() > 4 or day == holiday:
                    continue
                _add_day(db, rng, person, day, now, habit, skip, prefs)

        kinds = ("unknown_face", "no_id", "liveness_failed", "unknown_face")
        for index, kind in enumerate(kinds):
            person = None if kind == "unknown_face" else rng.choice(people)
            words = ALERT_WORDS[kind]
            db.add(
                Alert(
                    at=now - timedelta(hours=5 + index * 29),
                    kind=kind,
                    detail=f"{person.name} {words}" if person else words,
                    person_id=person.id if person else None,
                    reviewed=index > 1,
                )
            )
        db.commit()


def _add_day(db, rng, person, day: date, now: datetime, habit, skip, prefs) -> None:
    roll = rng.random()
    if roll < skip:
        if rng.random() < 0.5:
            note = rng.choice(("Medical appointment", "Annual leave", "Training"))
            db.add(
                Record(person_id=person.id, day=day, status="excused", source="manual", note=note)
            )
        return
    minutes = habit + rng.gauss(0, 6) + (rng.expovariate(1 / 25) if rng.random() < 0.08 else 0)
    start = datetime.combine(day, prefs.work_start)
    arrive = start + timedelta(minutes=minutes, seconds=rng.randrange(60))
    leave = datetime.combine(day, prefs.work_end) + timedelta(minutes=abs(rng.gauss(8, 14)))
    if arrive > now:
        return
    db.add(
        Record(
            person_id=person.id,
            day=day,
            status=status_at(arrive, prefs, True),
            check_in=arrive.replace(microsecond=0),
            check_out=leave.replace(microsecond=0) if leave < now else None,
            score=round(rng.uniform(0.62, 0.88), 3),
        )
    )
