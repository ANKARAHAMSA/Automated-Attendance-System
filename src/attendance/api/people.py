"""People, their enrolled faces and their badges."""

import csv
import io
import secrets
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

import segno
from fastapi import APIRouter, Body, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from attendance import files
from attendance.api.deps import Db, PersonDep, Prefs, ServicesDep, admin_session
from attendance.api.views import record_view
from attendance.db import Face, Person
from attendance.rolls import Roll, hours_worked, tally
from attendance.vision.faces import BadImage, decode, enrolment_problem
from attendance.vision.idcard import BADGE_PREFIX
from attendance.vision.models import ModelUnavailable

router = APIRouter(prefix="/api/people", tags=["people"], dependencies=[Depends(admin_session)])

MAX_FACES = 12
LOOKS_LIKE_SOMEONE_ELSE = 0.55

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class PersonIn(BaseModel):
    name: Required
    code: Text = ""
    department: Text = ""
    email: Text = ""
    starts_on: date | None = None


class PersonEdit(BaseModel):
    name: Required
    code: Required
    department: Text = ""
    email: Text = ""
    starts_on: date
    active: bool


def new_badge_token() -> str:
    return secrets.token_urlsafe(12)


def next_code(db) -> str:
    """The number after the highest plain-number ID in use."""
    numbers = [int(c) for c in db.scalars(select(Person.code)) if c.isascii() and c.isdigit()]
    return str(max(numbers, default=1000) + 1)


def person_view(person: Person, faces: int, photo: str | None) -> dict:
    return {
        "id": person.id,
        "code": person.code,
        "name": person.name,
        "department": person.department,
        "email": person.email,
        "starts_on": person.starts_on,
        "ends_on": person.ends_on,
        "active": person.active,
        "faces": faces,
        "photo": f"/api/images/faces/{photo}" if photo else None,
    }


def _view(person: Person) -> dict:
    return person_view(person, len(person.faces), person.faces[0].image if person.faces else None)


def _commit(db, code: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"Someone else already has the ID {code}.") from None


@router.get("")
def list_people(db: Db) -> list[dict]:
    # SQLite gives Face.image from the row that has the lowest id.
    rows = db.execute(
        select(Face.person_id, func.count(), Face.image, func.min(Face.id)).group_by(Face.person_id)
    )
    faces = {person: (count, image) for person, count, image, _ in rows}
    people = sorted(db.scalars(select(Person)), key=lambda p: p.name.casefold())
    return [person_view(p, *faces.get(p.id, (0, None))) for p in people]


@router.post("", status_code=201)
def add_person(body: PersonIn, db: Db) -> dict:
    code = body.code or next_code(db)
    person = Person(
        code=code,
        name=body.name,
        department=body.department,
        email=body.email,
        starts_on=body.starts_on or date.today(),
        badge_token=new_badge_token(),
    )
    db.add(person)
    _commit(db, code)
    return _view(person)


@router.post("/import")
def import_people(
    body: Annotated[bytes, Body(media_type="text/csv", max_length=1_000_000)], db: Db
):
    """Adds people from a CSV with a "name" column and optional code, department and email."""
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "Save the file as CSV UTF-8, then try again.") from None
    reader = csv.DictReader(io.StringIO(text))
    reader.fieldnames = [(name or "").strip().lower() for name in reader.fieldnames or []]
    if "name" not in reader.fieldnames:
        raise HTTPException(422, 'The first row needs a column called "name".')
    taken = set(db.scalars(select(Person.code)))
    number = int(next_code(db))
    added, skipped = 0, []
    for line, row in enumerate(reader, start=2):
        values = {
            key: (row.get(key) or "").strip()[:120]
            for key in ("name", "code", "department", "email")
        }
        if not values["name"]:
            continue
        if not values["code"]:
            while str(number) in taken:
                number += 1
            values["code"] = str(number)
        elif values["code"] in taken:
            skipped.append(f"Row {line}: ID {values['code']} is already in use")
            continue
        taken.add(values["code"])
        db.add(Person(**values, starts_on=date.today(), badge_token=new_badge_token()))
        added += 1
    db.commit()
    return {"added": added, "skipped": skipped}


@router.get("/{person_id}")
def get_one(person: PersonDep, db: Db, prefs: Prefs) -> dict:
    now = datetime.now()
    start = now.date() - timedelta(days=83)
    roll = Roll(db, prefs, start, now.date(), now, person_id=person.id)
    cells = [(day, roll.cell(person, day)) for day in roll.days]
    return {
        **_view(person),
        "samples": [
            {"id": f.id, "pose": f.pose, "photo": f"/api/images/faces/{f.image}"}
            for f in person.faces
        ],
        "totals": tally(cell.status for _, cell in cells),
        "hours": round(sum(hours_worked(cell.record) for _, cell in cells), 1),
        "days": [
            {"day": day, "status": cell.status, **record_view(cell.record)} for day, cell in cells
        ],
    }


@router.put("/{person_id}")
def edit_person(body: PersonEdit, person: PersonDep, db: Db, services: ServicesDep) -> dict:
    was_active = person.active
    person.name, person.code = body.name, body.code
    person.department, person.email = body.department, body.email
    person.starts_on = body.starts_on
    if was_active != body.active:
        person.ends_on = None if body.active else date.today()
    _commit(db, body.code)
    if was_active != body.active:
        services.reload_gallery()
    return _view(person)


@router.delete("/{person_id}", status_code=204)
def delete_person(person: PersonDep, db: Db, services: ServicesDep) -> None:
    """Erases the person: record history, face images and door snapshots of them."""
    images = [services.config.faces_dir / f.image for f in person.faces]
    images += [services.config.snapshots_dir / r.snapshot for r in person.records if r.snapshot]
    db.delete(person)
    db.commit()
    for path in images:
        path.unlink(missing_ok=True)
    services.reload_gallery()


# Faces


@router.post("/{person_id}/faces", status_code=201)
def add_face(
    person: PersonDep,
    db: Db,
    services: ServicesDep,
    image: Annotated[bytes, Body(media_type="image/jpeg", max_length=12_000_000)],
    pose: Literal["front", "left", "right", "any"] = "any",
    allow_similar: bool = False,
) -> dict:
    if len(person.faces) >= MAX_FACES:
        raise HTTPException(409, f"{MAX_FACES} pictures is the most one person can have.")
    try:
        picture = decode(image)
        faces = services.faces.detect(picture)
    except BadImage as error:
        raise HTTPException(422, str(error)) from None
    except ModelUnavailable as error:
        raise HTTPException(503, str(error)) from None
    problem = enrolment_problem(picture, faces, pose)
    if problem:
        raise HTTPException(422, problem)
    vector, crop = services.faces.embed(picture, faces[0])
    other = services.gallery.best(vector, exclude=person.id)
    if other and other.score >= LOOKS_LIKE_SOMEONE_ELSE and not allow_similar:
        name = db.get(Person, other.person_id).name
        raise HTTPException(409, f"This looks like {name}, who is already enrolled.")
    name = files.save_image(services.config.faces_dir, files.to_jpeg(crop, 92))
    face = Face(person_id=person.id, embedding=vector.tobytes(), pose=pose, image=name)
    db.add(face)
    db.commit()
    services.reload_gallery()
    return {"id": face.id, "pose": pose, "photo": f"/api/images/faces/{name}"}


@router.delete("/{person_id}/faces/{face_id}", status_code=204)
def delete_face(person: PersonDep, face_id: int, db: Db, services: ServicesDep) -> None:
    face = db.get(Face, face_id)
    if face is None or face.person_id != person.id:
        raise HTTPException(404, "That picture is already gone.")
    db.delete(face)
    db.commit()
    (services.config.faces_dir / face.image).unlink(missing_ok=True)
    services.reload_gallery()


# Badges


@router.get("/{person_id}/badge.svg")
def badge(person: PersonDep) -> Response:
    code = segno.make(BADGE_PREFIX + person.badge_token, error="m", micro=False)
    out = io.BytesIO()
    code.save(out, kind="svg", scale=4, border=4, xmldecl=False, light="#fff")
    return Response(
        out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"}
    )


@router.post("/{person_id}/badge", status_code=204)
def replace_badge(person: PersonDep, db: Db) -> None:
    """Makes the old printed badge stop working."""
    person.badge_token = new_badge_token()
    db.commit()
