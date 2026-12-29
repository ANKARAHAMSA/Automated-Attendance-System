from datetime import date, datetime, time

import pytest

from attendance.db import Holiday, Person, Record
from attendance.preferences import Preferences
from attendance.rolls import Roll, stamp, tally

PREFS = Preferences()  # 09:00 to 17:00, ten minutes' grace, Monday to Friday
MONDAY = date(2026, 3, 2)


def at(clock: str, day: date = MONDAY) -> datetime:
    return datetime.combine(day, time.fromisoformat(clock))


@pytest.fixture
def db(services):
    with services.session() as session:
        yield session


@pytest.fixture
def person(db):
    person = Person(code="1", name="Asha", starts_on=MONDAY, badge_token="t")
    db.add(person)
    db.commit()
    return person


def status(db, person, day, now, prefs=PREFS):
    roll = Roll(db, prefs, day, day, now)
    return roll.cell(person, day).status


@pytest.mark.parametrize(
    ("clock", "expected"),
    [("08:50", "present"), ("09:10", "present"), ("09:10:01", "late"), ("11:00", "late")],
)
def test_grace_period_decides_late(db, person, clock, expected):
    assert stamp(db, person, at(clock), 0.7, "", PREFS).record.status == expected


def test_nobody_is_late_on_a_day_off(db, person):
    saturday = date(2026, 3, 7)
    assert stamp(db, person, at("11:00", saturday), 0.7, "", PREFS).record.status == "present"
    db.add(Holiday(day=date(2026, 3, 3), name="Holiday"))
    record = stamp(db, person, at("11:00", date(2026, 3, 3)), 0.7, "", PREFS).record
    assert record.status == "present"


def test_first_seen_is_in_and_last_seen_is_out(db, person):
    assert stamp(db, person, at("08:55"), 0.7, "", PREFS).action == "in"
    assert stamp(db, person, at("09:20"), 0.7, "", PREFS).action == "already"
    assert stamp(db, person, at("12:30"), 0.7, "", PREFS).action == "out"
    assert stamp(db, person, at("12:40"), 0.7, "", PREFS).action == "already"
    record = stamp(db, person, at("17:05"), 0.7, "", PREFS).record
    assert (record.check_in, record.check_out) == (at("08:55"), at("17:05"))


def test_missing_day_is_waiting_then_absent(db, person):
    assert status(db, person, MONDAY, at("10:00")) == "waiting"
    assert status(db, person, MONDAY, at("17:00")) == "absent"
    assert status(db, person, MONDAY, at("08:00", date(2026, 3, 3))) == "absent"


def test_days_nobody_is_expected(db, person):
    later = at("18:00", date(2026, 3, 20))
    assert status(db, person, date(2026, 2, 27), later) == ""  # before they joined
    assert status(db, person, date(2026, 3, 7), later) == "off"  # Saturday
    assert status(db, person, date(2026, 3, 23), later) == ""  # still to come
    person.ends_on = date(2026, 3, 10)
    db.commit()
    assert status(db, person, date(2026, 3, 9), later) == "absent"
    assert status(db, person, date(2026, 3, 10), later) == ""


def test_absent_mark_is_replaced_when_they_turn_up(db, person):
    db.add(Record(person_id=person.id, day=MONDAY, status="absent", source="manual"))
    db.commit()
    result = stamp(db, person, at("10:00"), 0.7, "", PREFS)
    assert (result.action, result.record.status) == ("in", "late")


def test_excused_days_do_not_change_the_rate():
    assert tally(["present", "late", "absent", "excused", "off", ""])["rate"] == 0.6667
    assert tally(["excused"])["rate"] is None
