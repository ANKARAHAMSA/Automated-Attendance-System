"""A stand-in face engine, so the tests need no camera, photos or model download."""

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from attendance.app import create_app
from attendance.config import Config
from attendance.files import to_jpeg
from attendance.services import Services
from attendance.vision.faces import DetectedFace

PASSWORD = "correct horse"


def make_face(
    turn: float = 0.0, x: float = 200, width: float = 160, nose: float = 224, sure: float = 0.95
) -> DetectedFace:
    """A face with its nose moved by the given turn."""
    eyes = width * 0.4
    middle = x + width / 2
    row = [x, 120, width, 200, middle - eyes / 2, 180, middle + eyes / 2, 180,
           middle + turn * eyes, nose, middle - 25, 260, middle + 25, 260, sure]  # fmt: skip
    return DetectedFace(np.array(row, np.float32))


def person_vector(who: int) -> np.ndarray:
    return np.eye(128, dtype=np.float32)[who]


def photo(who: int | None = 1, turn: float = 0.0, badge: str | None = None) -> bytes:
    """A camera frame. The corner blocks tell FakeEngine who is there and how they are turned."""
    image = np.random.default_rng(0).integers(60, 200, (480, 640, 3), np.uint8)
    image[:32, :32] = 0 if who is None else who * 20
    image[:32, 32:64] = int(128 + turn * 100)
    if badge:
        import segno

        rows = np.array([list(r) for r in segno.make(badge, micro=False).matrix_iter(border=4)])
        code = cv2.resize(((1 - rows) * 255).astype(np.uint8), (200, 200), interpolation=0)
        image[260:460, 420:620] = code[..., None]
    return to_jpeg(image, 95)


class FakeEngine:
    def load(self):
        pass

    def detect(self, image):
        who = round(float(image[4:28, 4:28].mean()) / 20)
        if not who:
            return []
        self._who = who
        return [make_face((float(image[4:28, 36:60].mean()) - 128) / 100)]

    def embed(self, image, face):
        return person_vector(self._who), image[:112, :112]


@pytest.fixture
def services(tmp_path):
    config = Config(
        _env_file=None, data_dir=tmp_path / "data", telegram_token="", telegram_chat_id="",
        id_model=tmp_path / "best.pt",
    )  # fmt: skip
    services = Services(config, faces=FakeEngine())
    yield services
    services.stop()


@pytest.fixture
def anonymous(services):
    return TestClient(create_app(services=services))


@pytest.fixture
def client(anonymous):
    body = {"organisation": "Test school", "username": "Admin", "password": PASSWORD}
    assert anonymous.post("/api/auth/setup", json=body).status_code == 201
    return anonymous


@pytest.fixture
def add(client):
    def _add(name, who=None, **extra):
        person = client.post("/api/people", json={"name": name, **extra}).json()
        if who:
            answer = client.post(f"/api/people/{person['id']}/faces?pose=front", content=photo(who))
            assert answer.status_code == 201, answer.text
        return person

    return _add
