"""Face detection (YuNet), embeddings (SFace) and matching against enrolled people."""

import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from attendance.vision.models import ensure_models

MAX_SIDE = 960

# OpenCV 5 prints a harmless warning about its new engine each time a model loads.
cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)


@dataclass(frozen=True)
class DetectedFace:
    raw: np.ndarray  # the YuNet row: box, five landmarks, score

    @property
    def box(self) -> tuple[float, float, float, float]:
        x, y, w, h = (float(v) for v in self.raw[:4])
        return x, y, w, h

    @property
    def width(self) -> float:
        return float(self.raw[2])

    @property
    def confidence(self) -> float:
        return float(self.raw[14])

    @property
    def turn(self) -> float:
        """How far the head is turned: 0 facing the camera, positive to the person's own left.

        The nose is located on axes drawn from the eyes and mouth, and this is its position along
        the eye line, in eye-widths. A real nose sticks out, so it shifts when the head turns.
        On a flat photo it cannot: these coordinates stay the same however the photo is rotated
        or tilted, because the whole picture is squashed together.
        """
        return self._nose()[0]

    @property
    def nod(self) -> float:
        """The nose's place between eyes (0) and mouth (1): about 0.55 when looking level."""
        return self._nose()[1]

    def _nose(self) -> tuple[float, float]:
        right_eye, left_eye, nose, right_mouth, left_mouth = self.raw[4:14].reshape(5, 2)
        eyes = (right_eye + left_eye) / 2
        axes = np.column_stack([left_eye - right_eye, (right_mouth + left_mouth) / 2 - eyes])
        if abs(np.linalg.det(axes)) < 1e-3:
            return 0.0, 0.0
        turn, nod = np.linalg.solve(axes, nose - eyes)
        return float(turn), float(nod)


@dataclass(frozen=True)
class Match:
    person_id: int
    score: float


class BadImage(ValueError):
    pass


def decode(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if image is None:
        raise BadImage("That file is not an image we can read.")
    scale = MAX_SIDE / max(image.shape[:2])
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image


class FaceEngine:
    """The models are loaded on first use. OpenCV networks are not thread-safe, hence the lock."""

    def __init__(self, models_dir: Path):
        self._models_dir = models_dir
        self._lock = threading.Lock()
        self._detector = None
        self._recogniser = None

    def load(self) -> None:
        with self._lock:
            self._load()

    def _load(self) -> None:
        if self._recogniser is None:
            detector, recogniser = ensure_models(self._models_dir)
            self._detector = cv2.FaceDetectorYN.create(str(detector), "", (320, 320), 0.8)
            self._recogniser = cv2.FaceRecognizerSF.create(str(recogniser), "")

    def detect(self, image: np.ndarray) -> list[DetectedFace]:
        """All faces, largest first."""
        with self._lock:
            self._load()
            self._detector.setInputSize((image.shape[1], image.shape[0]))
            _, rows = self._detector.detect(image)
        faces = [DetectedFace(row) for row in rows] if rows is not None else []
        return sorted(faces, key=lambda face: -face.raw[2] * face.raw[3])

    def embed(self, image: np.ndarray, face: DetectedFace) -> tuple[np.ndarray, np.ndarray]:
        """Returns the unit-length embedding and the aligned 112x112 crop it came from."""
        with self._lock:
            self._load()
            crop = self._recogniser.alignCrop(image, face.raw)
            vector = self._recogniser.feature(crop).ravel().astype(np.float32)
        return vector / np.linalg.norm(vector), crop


class Gallery:
    """Every enrolled embedding, held in memory for matching."""

    def __init__(self):
        self._vectors = np.empty((0, 128), np.float32)
        self._people = np.empty(0, int)

    def replace(self, rows: list[tuple[int, bytes]]) -> None:
        vectors = [np.frombuffer(embedding, np.float32) for _, embedding in rows]
        # Swapped together at the end so a match never sees half of an update.
        self._vectors, self._people = (
            np.array(vectors, np.float32).reshape(-1, 128),
            np.array([person for person, _ in rows], int),
        )

    def __len__(self) -> int:
        return len(self._people)

    def best(self, vector: np.ndarray, exclude: int | None = None) -> Match | None:
        vectors, people = self._vectors, self._people
        if exclude is not None:
            keep = people != exclude
            vectors, people = vectors[keep], people[keep]
        if not len(people):
            return None
        scores = vectors @ vector
        top = int(scores.argmax())
        return Match(int(people[top]), float(scores[top]))

    def similarity(self, vector: np.ndarray, person_id: int) -> float:
        rows = self._vectors[self._people == person_id]
        return float((rows @ vector).max()) if len(rows) else 0.0


FRONT_LIMIT = 0.12
SIDE_RANGE = (0.16, 0.6)
MIN_FACE_WIDTH = 64


def enrolment_problem(image: np.ndarray, faces: list[DetectedFace], pose: str) -> str | None:
    """Why this picture should not be saved, in words the person at the camera can act on."""
    if not faces:
        return "No face in view. Look at the camera."
    if len(faces) > 1 and faces[1].width > faces[0].width * 0.5:
        return "More than one face in view. Only one person at a time."
    face = faces[0]
    if face.width < MIN_FACE_WIDTH:
        return "Move closer to the camera."
    x, y, w, h = (int(v) for v in face.box)
    height, width = image.shape[:2]
    if x < 0 or y < 0 or x + w > width or y + h > height:
        return "Move so your whole face is in view."
    gray = cv2.cvtColor(image[y : y + h, x : x + w], cv2.COLOR_BGR2GRAY)
    if gray.mean() < 45:
        return "Too dark. Face a light."
    if gray.mean() > 225:
        return "Too bright. Move away from the light."
    if cv2.Laplacian(cv2.resize(gray, (112, 112)), cv2.CV_64F).var() < 25:
        return "Blurry picture. Hold still."
    if pose == "front" and abs(face.turn) > FRONT_LIMIT:
        return "Look straight at the camera."
    if pose in ("left", "right"):
        turn = face.turn if pose == "left" else -face.turn
        if turn < SIDE_RANGE[0]:
            return f"Turn your head a little to your {pose}."
        if turn > SIDE_RANGE[1]:
            return "That is too far. Turn back a little."
    return None
