"""What an administrator can change from the Settings page."""

from datetime import time
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from attendance.db import Preference

AlertKind = Literal["check_in", "unknown_face", "liveness_failed", "no_id", "wrong_badge"]


class Preferences(BaseModel):
    organisation: Annotated[str, Field(max_length=80)] = ""

    work_start: time = time(9, 0)
    work_end: time = time(17, 0)
    grace_minutes: Annotated[int, Field(ge=0, le=240)] = 10
    workdays: Annotated[list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1)] = [
        0, 1, 2, 3, 4,
    ]  # fmt: skip
    # Being seen again this long after checking in counts as checking out.
    checkout_after_minutes: Annotated[int, Field(ge=1, le=720)] = 30

    match_threshold: Annotated[float, Field(ge=0.4, le=0.8)] = 0.5
    liveness: bool = True
    id_check: Literal["off", "badge", "model"] = "off"
    id_confidence: Annotated[float, Field(ge=0.1, le=0.95)] = 0.25
    voice: bool = True

    keep_snapshots_days: Annotated[int, Field(ge=0, le=365)] = 30

    notify: list[AlertKind] = ["unknown_face", "liveness_failed", "no_id", "wrong_badge"]
    notify_photos: bool = False
    notify_summary: bool = False

    @model_validator(mode="after")
    def _check(self):
        if self.work_end <= self.work_start:
            raise ValueError("The day has to end after it starts.")
        self.workdays = sorted(set(self.workdays))
        return self


def load(db: Session) -> Preferences:
    row = db.get(Preference, "preferences")
    return Preferences.model_validate(row.value) if row else Preferences()


def save(db: Session, prefs: Preferences) -> None:
    db.merge(Preference(key="preferences", value=prefs.model_dump(mode="json")))
    db.commit()
