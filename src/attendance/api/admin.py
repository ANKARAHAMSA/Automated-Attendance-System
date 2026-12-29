"""Alerts, settings, holidays and private images."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select, update

from attendance import files, preferences
from attendance.api.deps import Db, Prefs, ServicesDep, admin_session
from attendance.api.views import snapshot_url
from attendance.db import Alert, Holiday
from attendance.notify import NotifyError
from attendance.preferences import Preferences

router = APIRouter(prefix="/api", tags=["admin"], dependencies=[Depends(admin_session)])


@router.get("/alerts")
def list_alerts(db: Db, only_open: bool = False, limit: int = 100) -> dict:
    query = select(Alert).order_by(Alert.at.desc()).limit(min(max(limit, 1), 500))
    if only_open:
        query = query.where(Alert.reviewed.is_(False))
    return {
        "open": db.scalar(select(func.count()).select_from(Alert).where(Alert.reviewed.is_(False))),
        "alerts": [
            {
                "id": a.id,
                "at": a.at,
                "kind": a.kind,
                "detail": a.detail,
                "person_id": a.person_id,
                "snapshot": snapshot_url(a.snapshot),
                "reviewed": a.reviewed,
            }
            for a in db.scalars(query)
        ],
    }


@router.post("/alerts/review-all", status_code=204)
def review_all(db: Db) -> None:
    db.execute(update(Alert).where(Alert.reviewed.is_(False)).values(reviewed=True))
    db.commit()


@router.post("/alerts/{alert_id}/review", status_code=204)
def review(alert_id: int, db: Db) -> None:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "That alert no longer exists.")
    alert.reviewed = True
    db.commit()


@router.get("/settings")
def get_settings(prefs: Prefs, services: ServicesDep) -> dict:
    return {
        "preferences": prefs,
        "telegram_ready": services.telegram.ready,
        "telegram_error": services.telegram.last_error,
        "id_model_problem": services.id_model.problem,
    }


@router.put("/settings")
def save_settings(body: Preferences, db: Db, services: ServicesDep) -> dict:
    if body.id_check == "model" and services.id_model.problem:
        raise HTTPException(
            422, f"Your ID card model can't be used yet. {services.id_model.problem}"
        )
    before = preferences.load(db)
    preferences.save(db, body)
    if body.keep_snapshots_days < before.keep_snapshots_days:
        files.purge_snapshots(services.config.snapshots_dir, body.keep_snapshots_days, date.today())
    return get_settings(body, services)


@router.post("/settings/test-message", status_code=204)
def test_message(services: ServicesDep) -> None:
    if not services.telegram.ready:
        raise HTTPException(409, "Add the Telegram token and chat ID to .env, then restart.")
    try:
        services.telegram.send("Attendance can reach this chat.")
    except NotifyError as error:
        raise HTTPException(502, str(error)) from None


class HolidayIn(BaseModel):
    day: date
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


@router.get("/holidays")
def list_holidays(db: Db) -> list[dict]:
    rows = db.scalars(select(Holiday).order_by(Holiday.day))
    return [{"day": h.day, "name": h.name} for h in rows]


@router.post("/holidays", status_code=201)
def add_holiday(body: HolidayIn, db: Db) -> dict:
    db.merge(Holiday(day=body.day, name=body.name))
    db.commit()
    return {"day": body.day, "name": body.name}


@router.delete("/holidays/{day}", status_code=204)
def delete_holiday(day: date, db: Db) -> None:
    holiday = db.get(Holiday, day)
    if holiday:
        db.delete(holiday)
        db.commit()


@router.get("/images/{kind}/{name:path}")
def image(kind: Literal["faces", "snapshots"], name: str, services: ServicesDep) -> FileResponse:
    config = services.config
    root = (config.faces_dir if kind == "faces" else config.snapshots_dir).resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or path.suffix != ".jpg" or not path.is_file():
        raise HTTPException(404, "That picture has been deleted.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})
