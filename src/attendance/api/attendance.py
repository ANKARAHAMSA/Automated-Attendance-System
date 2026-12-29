"""The day roll, the month register, corrections, reports and exports."""

import csv
import io
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from attendance.api.deps import Db, PersonDep, Prefs, admin_session
from attendance.api.views import record_view
from attendance.db import Alert, Face, Holiday, Record
from attendance.rolls import Roll, hours_worked, status_at, tally

router = APIRouter(prefix="/api", tags=["attendance"], dependencies=[Depends(admin_session)])

MAX_RANGE_DAYS = 366


def _brief(person) -> dict:
    return {
        "id": person.id,
        "code": person.code,
        "name": person.name,
        "department": person.department,
    }


@router.get("/today")
def today(db: Db, prefs: Prefs, day: date | None = None) -> dict:
    now = datetime.now()
    day = day or now.date()
    roll = Roll(db, prefs, day, day, now)
    rows = db.execute(
        select(Face.person_id, Face.image, func.min(Face.id)).group_by(Face.person_id)
    )
    photos = {person: image for person, image, _ in rows}
    people = []
    for person in roll.people:
        cell = roll.cell(person, day)
        photo = photos.get(person.id)
        people.append(
            {
                **_brief(person),
                "photo": f"/api/images/faces/{photo}" if photo else None,
                "status": cell.status,
                **record_view(cell.record),
            }
        )
    return {
        "day": day,
        "now": now,
        "workday": roll.is_workday(day),
        "holiday": roll.holidays.get(day),
        "work_start": prefs.work_start,
        "work_end": prefs.work_end,
        "people": people,
        "open_alerts": db.scalar(
            select(func.count()).select_from(Alert).where(Alert.reviewed.is_(False))
        ),
    }


@router.get("/register")
def register(
    db: Db,
    prefs: Prefs,
    month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")],
    department: str | None = None,
) -> dict:
    try:
        start = date.fromisoformat(f"{month}-01")
    except ValueError:
        raise HTTPException(422, "Pick a month.") from None
    end = (start + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    now = datetime.now()
    roll = Roll(db, prefs, start, end, now, department)
    people = []
    for person in roll.people:
        cells = [roll.cell(person, day) for day in roll.days]
        people.append(
            {
                **_brief(person),
                "days": [{"status": c.status, **record_view(c.record)} for c in cells],
                "totals": tally(c.status for c in cells),
            }
        )
    return {
        "days": [
            {"day": d, "workday": roll.is_workday(d), "holiday": roll.holidays.get(d)}
            for d in roll.days
        ],
        "people": people,
    }


class RecordIn(BaseModel):
    status: Literal["auto", "present", "late", "absent", "excused"]
    check_in: time | None = None
    check_out: time | None = None
    note: Annotated[str, Field(max_length=300)] = ""


@router.put("/people/{person_id}/days/{day}")
def correct(person: PersonDep, day: date, body: RecordIn, db: Db, prefs: Prefs) -> dict:
    """A correction made by hand. "auto" works out present or late from the arrival time."""
    if day > date.today() and body.status != "excused":
        raise HTTPException(422, "Only excused leave can be entered for a future day.")
    status = body.status
    here = status in ("auto", "present", "late")
    check_in = datetime.combine(day, body.check_in) if here and body.check_in else None
    check_out = datetime.combine(day, body.check_out) if here and body.check_out else None
    if check_out and not check_in:
        raise HTTPException(422, "Enter the arrival time as well.")
    if check_in and check_out and check_out <= check_in:
        raise HTTPException(422, "Leaving has to be after arriving.")
    if status == "auto":
        if not check_in:
            raise HTTPException(422, "Enter the arrival time.")
        workday = day.weekday() in prefs.workdays and db.get(Holiday, day) is None
        status = status_at(check_in, prefs, workday)

    record = db.scalar(select(Record).where(Record.person_id == person.id, Record.day == day))
    if record is None:
        record = Record(person_id=person.id, day=day)
        db.add(record)
    record.status, record.check_in, record.check_out = status, check_in, check_out
    record.note, record.source = body.note.strip(), "manual"
    db.commit()
    return {"status": record.status, **record_view(record)}


@router.delete("/people/{person_id}/days/{day}", status_code=204)
def clear(person: PersonDep, day: date, db: Db) -> None:
    record = db.scalar(select(Record).where(Record.person_id == person.id, Record.day == day))
    if record:
        db.delete(record)
        db.commit()


# Reports


def _report_roll(
    db: Db,
    prefs: Prefs,
    start: date,
    end: date,
    department: str | None = None,
) -> Roll:
    if end < start:
        raise HTTPException(422, "The end date is before the start date.")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise HTTPException(422, "Pick a range of one year or less.")
    return Roll(db, prefs, start, end, datetime.now(), department)


ReportRoll = Annotated[Roll, Depends(_report_roll)]


def _person_rows(roll: Roll) -> list[dict]:
    rows = []
    for person in roll.people:
        cells = [roll.cell(person, day) for day in roll.days]
        rows.append(
            {
                **_brief(person),
                **tally(c.status for c in cells),
                "hours": round(sum(hours_worked(c.record) for c in cells), 1),
            }
        )
    return rows


@router.get("/reports")
def report(roll: ReportRoll) -> dict:
    last = min(roll.days[-1], roll.now.date())
    days = [d for d in roll.days if d <= last and roll.is_workday(d)]
    daily = []
    for day in days:
        statuses = [roll.cell(person, day).status for person in roll.people]
        if any(statuses):  # leaves out days before anyone was on the register
            daily.append({"day": day, **tally(statuses)})
    arrivals: dict[int, int] = {}
    for person in roll.people:
        for day in roll.days:
            record = roll.cell(person, day).record
            if record and record.check_in:
                slot = (record.check_in.hour * 60 + record.check_in.minute) // 15 * 15
                arrivals[slot] = arrivals.get(slot, 0) + 1
    people = _person_rows(roll)
    totals = {key: sum(p[key] for p in people) for key in ("present", "late", "absent", "excused")}
    due = totals["present"] + totals["late"] + totals["absent"]
    totals["rate"] = round((totals["present"] + totals["late"]) / due, 4) if due else None
    return {
        "days": daily,
        "arrivals": [{"minute": m, "count": n} for m, n in sorted(arrivals.items())],
        "late_after": roll.prefs.work_start.hour * 60
        + roll.prefs.work_start.minute
        + roll.prefs.grace_minutes,
        "people": people,
        "totals": totals,
    }


def _safe(value):
    """Stops a spreadsheet from running a name such as "=cmd()" as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


SUMMARY_HEAD = [
    "ID", "Name", "Department", "Present", "Late", "Absent", "Excused", "Attendance", "Hours",
]  # fmt: skip
DETAIL_HEAD = ["Date", "ID", "Name", "Department", "Status", "Arrived", "Left", "Hours", "Note"]


def _summary_rows(roll: Roll):
    for p in _person_rows(roll):
        yield [p["code"], p["name"], p["department"], p["present"], p["late"], p["absent"],
               p["excused"], p["rate"], p["hours"]]  # fmt: skip


def _detail_rows(roll: Roll):
    for day in roll.days:
        for person in roll.people:
            cell = roll.cell(person, day)
            if cell.status in ("", "off", "waiting"):
                continue
            record = cell.record
            yield [
                day,
                person.code,
                person.name,
                person.department,
                cell.status.capitalize(),
                record.check_in.time().replace(microsecond=0) if record and record.check_in else "",
                record.check_out.time().replace(microsecond=0)
                if record and record.check_out
                else "",
                round(hours_worked(record), 2) or "",
                record.note if record else "",
            ]


@router.get("/reports/export.{kind}")
def export(kind: Literal["csv", "xlsx"], roll: ReportRoll) -> Response:
    name = f"attendance-{roll.days[0]}-to-{roll.days[-1]}.{kind}"
    if kind == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(DETAIL_HEAD)
        writer.writerows([_safe(v) for v in row] for row in _detail_rows(roll))
        body, media = out.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8"
    else:
        book = Workbook()
        summary, detail = book.active, book.create_sheet("Day by day")
        summary.title = "Summary"
        for sheet, head, rows, widths in (
            (summary, SUMMARY_HEAD, _summary_rows(roll), (10, 28, 20, 9, 9, 9, 9, 12, 9)),
            (detail, DETAIL_HEAD, _detail_rows(roll), (12, 10, 28, 20, 10, 10, 10, 9, 40)),
        ):
            sheet.append(head)
            for row in rows:
                sheet.append([_safe(v) for v in row])
            for cell in sheet[1]:
                cell.font = Font(bold=True)
            for index, width in enumerate(widths, start=1):
                sheet.column_dimensions[get_column_letter(index)].width = width
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
        for (cell,) in summary.iter_rows(min_row=2, min_col=8, max_col=8):
            cell.number_format = "0%"
        buffer = io.BytesIO()
        book.save(buffer)
        body = buffer.getvalue()
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )
