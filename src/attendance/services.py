"""The long-lived pieces the API shares, and the hourly housekeeping."""

import logging
import threading
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from attendance import files, preferences
from attendance.config import Config
from attendance.db import Alert, Face, Person, Preference, make_engine
from attendance.notify import Telegram
from attendance.preferences import Preferences
from attendance.rolls import Roll, tally
from attendance.security import Throttle
from attendance.vision.faces import FaceEngine, Gallery
from attendance.vision.idcard import BadgeReader, IdCardModel

log = logging.getLogger(__name__)

ALERT_WORDS = {
    "unknown_face": "Someone who is not enrolled was at the door",
    "liveness_failed": "did not pass the live-person check",
    "no_id": "was recognised but showed no ID",
    "wrong_badge": "showed a badge that is not theirs",
}


class Services:
    def __init__(self, config: Config, faces: FaceEngine | None = None):
        config.make_dirs()
        self.config = config
        self.engine = make_engine(config.database)
        self.session = sessionmaker(self.engine, expire_on_commit=False)
        self.faces = faces or FaceEngine(config.models_dir)
        self.gallery = Gallery()
        self.badges = BadgeReader()
        self.id_model = IdCardModel(config.id_model)
        self.telegram = Telegram(config)
        self.throttle = Throttle()
        self._stop = threading.Event()
        self.reload_gallery()

    def reload_gallery(self) -> None:
        with self.session() as db:
            rows = db.execute(
                select(Face.person_id, Face.embedding).join(Person).where(Person.ends_on.is_(None))
            )
            self.gallery.replace([(person, embedding) for person, embedding in rows])

    def raise_alert(
        self, db: Session, prefs: Preferences, kind: str, person: Person | None, image, now
    ) -> None:
        words = ALERT_WORDS[kind]
        detail = f"{person.name} {words}" if person else words
        jpeg = files.to_jpeg(image)
        name = files.save_image(self.config.snapshots_dir, jpeg, now.date().isoformat())
        db.add(Alert(at=now, kind=kind, detail=detail, person_id=person and person.id,
                     snapshot=name))  # fmt: skip
        db.commit()
        self.notify(prefs, kind, f"{detail}, {now:%H:%M}.", jpeg)

    def notify(self, prefs: Preferences, kind: str, text: str, jpeg: bytes | None = None) -> None:
        if kind in prefs.notify:
            self.telegram.queue(text, jpeg if prefs.notify_photos else None)

    # Housekeeping

    def start(self) -> None:
        threading.Thread(target=self._loop, name="housekeeping", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self.telegram.close()
        self.engine.dispose()

    def _loop(self) -> None:
        purged_on: date | None = None
        while True:
            now = datetime.now()
            try:
                with self.session() as db:
                    prefs = preferences.load(db)
                    if purged_on != now.date():
                        files.purge_snapshots(
                            self.config.snapshots_dir, prefs.keep_snapshots_days, now.date()
                        )
                        purged_on = now.date()
                    self.send_summary(db, prefs, now)
            except Exception:
                log.exception("Housekeeping failed; trying again in a minute")
            if self._stop.wait(60):
                return

    def send_summary(self, db: Session, prefs: Preferences, now: datetime) -> bool:
        """Once per workday, after the day ends."""
        today = now.date()
        if not (prefs.notify_summary and self.telegram.ready) or now.time() < prefs.work_end:
            return False
        sent = db.get(Preference, "summary_sent")
        if sent and sent.value["day"] == today.isoformat():
            return False
        roll = Roll(db, prefs, today, today, now)
        if not roll.people or not roll.is_workday(today):
            return False
        cells = [(p, roll.cell(p, today).status) for p in roll.people]
        counts = tally(status for _, status in cells)
        lines = [
            f"{today:%A %d %B}: {counts['present'] + counts['late']} came in, "
            f"{counts['late']} late, {counts['absent']} absent, {counts['excused']} excused."
        ]
        absent = [p.name for p, status in cells if status == "absent"]
        if absent:
            more = f" and {len(absent) - 30} more" if len(absent) > 30 else ""
            lines.append("Absent: " + ", ".join(absent[:30]) + more)
        self.telegram.queue("\n".join(lines))
        db.merge(Preference(key="summary_sent", value={"day": today.isoformat()}))
        db.commit()
        return True
