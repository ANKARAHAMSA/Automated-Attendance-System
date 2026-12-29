"""The two ways to check an ID: a printed QR badge, or your own trained YOLO model."""

import importlib.util
import logging
import threading
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

BADGE_PREFIX = "ATT1:"


class BadgeReader:
    def __init__(self):
        self._lock = threading.Lock()
        self._detector = cv2.QRCodeDetector()

    def read(self, image: np.ndarray) -> str | None:
        """The badge token in view, if any. Other QR codes are ignored."""
        with self._lock:
            try:
                text, _, _ = self._detector.detectAndDecode(image)
            except (cv2.error, UnicodeDecodeError):  # damaged codes can upset the decoder
                return None
        return text.removeprefix(BADGE_PREFIX) if text.startswith(BADGE_PREFIX) else None


class IdCardModel:
    """Any detection above the confidence limit counts as an ID card or lanyard."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._model = None

    @property
    def problem(self) -> str | None:
        if not self.path.is_file():
            return f"No model file at {self.path}."
        if importlib.util.find_spec("ultralytics") is None:
            return 'Ultralytics is not installed. Run "uv sync --extra idcard".'
        return None

    def detect(self, image: np.ndarray, confidence: float) -> bool:
        with self._lock:
            if self._model is None:
                from ultralytics import YOLO

                self._model = YOLO(str(self.path))
            result = self._model.predict(image, conf=confidence, verbose=False)[0]
        return len(result.boxes) > 0
