"""Face images and door snapshots on disk."""

import shutil
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import cv2
import numpy as np


def to_jpeg(image: np.ndarray, quality: int = 82) -> bytes:
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("Could not encode the image.")
    return data.tobytes()


def save_image(folder: Path, data: bytes, group: str = "") -> str:
    """Returns the name relative to folder, which is what the database keeps."""
    name = f"{group}/{uuid.uuid4().hex}.jpg" if group else f"{uuid.uuid4().hex}.jpg"
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return name


def save_snapshot(folder: Path, image: np.ndarray, now: datetime) -> str:
    return save_image(folder, to_jpeg(image), now.date().isoformat())


def purge_snapshots(folder: Path, keep_days: int, today: date) -> int:
    """Deletes day folders older than keep_days. Zero keeps only today's."""
    removed = 0
    for path in folder.iterdir():
        try:
            day = date.fromisoformat(path.name)
        except ValueError:
            continue
        if day < today - timedelta(days=keep_days):
            shutil.rmtree(path, ignore_errors=True)
            removed += 1
    return removed
