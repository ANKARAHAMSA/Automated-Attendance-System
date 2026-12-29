"""The door screen: takes camera frames, answers with what to show."""

import secrets
import threading
import time
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException
from sqlalchemy import select

from attendance import files
from attendance.api.deps import Db, Prefs, ServicesDep, SignedIn
from attendance.db import Person
from attendance.preferences import Preferences
from attendance.rolls import stamp
from attendance.services import Services
from attendance.vision.checkpoint import Checkpoint, Checks
from attendance.vision.faces import BadImage, decode
from attendance.vision.models import ModelUnavailable

router = APIRouter(prefix="/api/kiosk", tags=["kiosk"])

IDLE_SECONDS = 900
MAX_CAMERAS = 16


class Camera:
    def __init__(self, checkpoint: Checkpoint):
        self.checkpoint = checkpoint
        self.lock = threading.Lock()
        self.used = time.monotonic()
        self.last_words: dict | None = None  # repeated while the result stays on screen


class Cameras:
    """Open kiosk screens, dropped when they go quiet."""

    def __init__(self):
        self._items: dict[str, Camera] = {}
        self._lock = threading.Lock()

    def open(self, checkpoint: Checkpoint) -> str:
        with self._lock:
            now = time.monotonic()
            self._items = {k: c for k, c in self._items.items() if now - c.used < IDLE_SECONDS}
            while len(self._items) >= MAX_CAMERAS:
                del self._items[min(self._items, key=lambda k: self._items[k].used)]
            key = secrets.token_urlsafe(12)
            self._items[key] = Camera(checkpoint)
            return key

    def get(self, key: str) -> Camera | None:
        with self._lock:
            camera = self._items.get(key)
            if camera:
                camera.used = time.monotonic()
            return camera


cameras = Cameras()


@router.post("/cameras", status_code=201)
def open_camera(_: SignedIn, services: ServicesDep, prefs: Prefs) -> dict:
    try:
        services.faces.load()
    except ModelUnavailable as error:
        raise HTTPException(503, str(error)) from None
    if prefs.id_check == "model" and services.id_model.problem:
        raise HTTPException(
            503, f"ID cards can't be checked, so the door is closed. {services.id_model.problem}"
        )

    def read_badge(image) -> int | None:
        token = services.badges.read(image)
        if token is None:
            return None
        with services.session() as db:
            return db.scalar(select(Person.id).where(Person.badge_token == token)) or -1

    checkpoint = Checkpoint(
        gallery=services.gallery,
        read_badge=read_badge,
        detect_id=lambda image: services.id_model.detect(image, prefs.id_confidence),
    )
    return {
        "camera": cameras.open(checkpoint),
        "organisation": prefs.organisation,
        "voice": prefs.voice,
        "enrolled": len(services.gallery) > 0,
    }


@router.post("/cameras/{key}/frame")
def frame(
    key: str,
    _: SignedIn,
    db: Db,
    services: ServicesDep,
    prefs: Prefs,
    image: Annotated[bytes, Body(media_type="image/jpeg", max_length=3_000_000)],
) -> dict:
    camera = cameras.get(key)
    if camera is None:
        raise HTTPException(410, "This screen was idle for too long. Reconnecting.")
    try:
        picture = decode(image)
    except BadImage as error:
        raise HTTPException(422, str(error)) from None
    with camera.lock:
        faces = services.faces.detect(picture)
        view = camera.checkpoint.update(
            picture,
            faces,
            lambda face: services.faces.embed(picture, face)[0],
            Checks(prefs.match_threshold, prefs.liveness, prefs.id_check),
            time.monotonic(),
        )
        person = db.get(Person, view.person_id) if view.person_id else None
        now = datetime.now()
        if view.alert:
            services.raise_alert(db, prefs, view.problem, person, picture, now)
        if view.accepted and person:
            camera.last_words = _record(db, services, prefs, person, view.score, picture, now)
        elif view.step not in ("done", "failed"):
            camera.last_words = None

        height, width = picture.shape[:2]
        x, y, w, h = view.box or (0, 0, 0, 0)
        return {
            "step": view.step,
            "name": person.name if person else None,
            "turn": view.turn,
            "problem": view.problem,
            "id_check": prefs.id_check,
            # As fractions of the frame, so the page can draw it at any size.
            "box": [x / width, y / height, w / width, h / height] if view.box else None,
            "result": camera.last_words if view.step == "done" else None,
        }


def _record(db, services: Services, prefs: Preferences, person, score, picture, now) -> dict:
    jpeg = files.to_jpeg(picture)
    name = files.save_image(services.config.snapshots_dir, jpeg, now.date().isoformat())
    stamped = stamp(db, person, now, score, name, prefs)
    record = stamped.record
    if stamped.action != "in":
        (services.config.snapshots_dir / name).unlink(missing_ok=True)
    if stamped.action != "already":
        verb = "arrived" if stamped.action == "in" else "left"
        late = " (late)" if stamped.action == "in" and record.status == "late" else ""
        services.notify(prefs, "check_in", f"{person.name} {verb} at {now:%H:%M}{late}.", jpeg)
    return {
        "action": stamped.action,
        "status": record.status,
        "check_in": record.check_in,
        "check_out": record.check_out,
    }
