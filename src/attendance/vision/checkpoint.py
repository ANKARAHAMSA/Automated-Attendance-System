"""The door check: who is it, are they really there, do they have their ID.

One Checkpoint follows one camera. It takes frames and says what to show; it does not touch
the database, so every step can be tested with plain numbers.
"""

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from attendance.vision.faces import DetectedFace, Gallery

FRAMES_TO_MATCH = 3
FRAMES_TO_REJECT = 10
FRAMES_TO_TURN = 3
MIN_FACE_WIDTH = 56
TURN_AWAY = 0.28  # roughly a 25 degree head turn
TURN_LIMIT = 1.5  # beyond this the face is side-on and the measurement is noise
# Landmarks on a photo held nearly edge-on are guesswork and can look like a turn. The detector is
# unsure of such faces, so only confident ones count.
TURN_CONFIDENCE = 0.9
FACING = 0.3
LEVEL = (0.46, 0.66)
FOLLOW_SCORE = 0.35  # lower than the match threshold: the head is turned while we follow it
LOST_AFTER = 1.2
LIVENESS_TIMEOUT = 12.0
ID_TIMEOUT = 15.0
RESULT_SECONDS = 3.5
LOST_AFTER_ID = 3.0  # people cover their face with the badge for a moment
ALERT_COOLDOWN = 60.0  # one alert a minute for the same person and problem

Step = Literal["idle", "closer", "matching", "unknown", "liveness", "id", "done", "failed"]


@dataclass
class View:
    """What the kiosk shows for one frame."""

    step: Step
    person_id: int | None = None
    turn: Literal["left", "right"] | None = None
    problem: str | None = None  # an alert kind
    box: tuple[float, float, float, float] | None = None
    # Set on the single frame where something has to be written down.
    accepted: bool = False
    alert: bool = False
    score: float = 0.0


@dataclass
class Checks:
    threshold: float
    liveness: bool
    id_check: Literal["off", "badge", "model"]


@dataclass
class Checkpoint:
    gallery: Gallery
    read_badge: Callable[[np.ndarray], int | None]  # the owner's person id, -1 if unrecognised
    detect_id: Callable[[np.ndarray], bool]
    pick_direction: Callable[[], str] = field(default=lambda: secrets.choice(("left", "right")))

    def __post_init__(self):
        self._alerted: dict[tuple[str, int | None], float] = {}
        self._result: View | None = None
        self._result_until = 0.0
        self._finished_person: int | None = None
        self._last_seen = 0.0
        self._restart()

    def _restart(self) -> None:
        self._step: Step = "matching"
        self._person: int | None = None
        self._score = 0.0
        self._streak = 0
        self._misses = 0
        self._turned = 0
        self._direction: str | None = None
        self._deadline = 0.0
        self._last_box: tuple[float, float, float, float] | None = None

    def update(
        self,
        image: np.ndarray,
        faces: list[DetectedFace],
        embed: Callable[[DetectedFace], np.ndarray],
        checks: Checks,
        now: float,
    ) -> View:
        face = faces[0] if faces else None
        box = face.box if face else None

        if self._result:
            if now < self._result_until:
                return View(self._result.step, self._result.person_id,
                            problem=self._result.problem, box=box)  # fmt: skip
            self._result = None

        away = now - self._last_seen
        lost = away > (LOST_AFTER_ID if self._step == "id" else LOST_AFTER)
        if face is None:
            if lost:
                self._restart()
                self._finished_person = None
                return View("idle")
            return (
                self._check_id(image, checks, now, None) if self._step == "id" else self._view(None)
            )

        # Someone else stepping in halfway must start again, not inherit the first person's match.
        if self._person is not None and (lost or self._jumped(box)):
            self._restart()
        self._last_seen, self._last_box = now, box

        if face.width < MIN_FACE_WIDTH and self._step == "matching":
            return View("closer", box=box)

        if self._step == "matching":
            return self._match(image, face, embed, checks, now)

        if self._step == "liveness":
            if now > self._deadline:
                return self._finish("liveness_failed", now, box)
            turn = face.turn if self._direction == "left" else -face.turn
            if not TURN_AWAY <= turn <= TURN_LIMIT or face.confidence < TURN_CONFIDENCE:
                self._turned = 0
            elif self.gallery.similarity(embed(face), self._person) < FOLLOW_SCORE:
                self._restart()
                return View("matching", box=box)
            else:
                self._turned += 1
            if self._turned >= FRAMES_TO_TURN:
                return self._after_liveness(checks, now, box)
            return self._view(box)

        if (
            abs(face.turn) < FACING
            and self.gallery.similarity(embed(face), self._person) < FOLLOW_SCORE
        ):
            self._restart()
            return View("matching", box=box)
        return self._check_id(image, checks, now, box)

    def _check_id(self, image, checks: Checks, now: float, box) -> View:
        if checks.id_check == "badge":
            owner = self.read_badge(image)
            if owner == self._person:
                return self._finish(None, now, box)
            if owner is not None:
                return self._finish("wrong_badge", now, box)
        elif checks.id_check == "off" or self.detect_id(image):
            return self._finish(None, now, box)
        if now > self._deadline:
            return self._finish("no_id", now, box)
        return self._view(box)

    def _match(self, image, face, embed, checks, now) -> View:
        box = face.box
        if abs(face.turn) > FACING:
            return self._view(box)  # wait until they look at the camera
        vector = embed(face)
        match = self.gallery.best(vector)
        if match is None or match.score < checks.threshold:
            self._streak = 0
            self._person = None
            if (
                self._finished_person is not None
                and self.gallery.similarity(vector, self._finished_person) >= FOLLOW_SCORE
            ):
                return View("done", self._finished_person, box=box)
            # Looking at the floor makes anyone hard to recognise. That is not being a stranger.
            if LEVEL[0] <= face.nod <= LEVEL[1]:
                self._misses += 1
            if self._misses < FRAMES_TO_REJECT:
                return self._view(box)
            alert = self._should_alert("unknown_face", None, now)
            return View("unknown", box=box, alert=alert, problem="unknown_face")

        if match.person_id == self._finished_person:
            # Still standing there after being recorded.
            return View("done", match.person_id, box=box)
        self._streak = self._streak + 1 if match.person_id == self._person else 1
        self._person, self._score = match.person_id, match.score
        if self._streak < FRAMES_TO_MATCH:
            return View("matching", box=box)
        self._misses = 0
        self._finished_person = None
        if checks.liveness:
            self._step = "liveness"
            self._direction = self.pick_direction()
            self._deadline = now + LIVENESS_TIMEOUT
            return self._view(box)
        return self._after_liveness(checks, now, box)

    def _after_liveness(self, checks: Checks, now: float, box) -> View:
        if checks.id_check == "off":
            return self._finish(None, now, box)
        self._step = "id"
        self._deadline = now + ID_TIMEOUT
        return self._view(box)

    def _finish(self, problem: str | None, now: float, box) -> View:
        view = View(
            "failed" if problem else "done",
            self._person,
            problem=problem,
            box=box,
            accepted=problem is None,
            alert=problem is not None and self._should_alert(problem, self._person, now),
            score=self._score,
        )
        if problem is None:
            self._finished_person = self._person
        self._result, self._result_until = view, now + RESULT_SECONDS
        self._restart()
        return view

    def _should_alert(self, problem: str, person: int | None, now: float) -> bool:
        if now - self._alerted.get((problem, person), -ALERT_COOLDOWN) < ALERT_COOLDOWN:
            return False
        self._alerted[problem, person] = now
        return True

    def _view(self, box) -> View:
        shown = self._person if self._step != "matching" else None
        turn = self._direction if self._step == "liveness" else None
        return View(self._step, shown, turn=turn, box=box)

    def _jumped(self, box) -> bool:
        if self._last_box is None:
            return False
        x, y, w, h = self._last_box
        moved = np.hypot(box[0] + box[2] / 2 - x - w / 2, box[1] + box[3] / 2 - y - h / 2)
        return moved > max(w, box[2])
