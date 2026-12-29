"""Fetches the two OpenCV Zoo face models once and checks they are the published files."""

import hashlib
import logging
import os
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

_BASE = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"
MODELS = {
    "face_detection_yunet_2023mar.onnx": (
        f"{_BASE}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "face_recognition_sface_2021dec.onnx": (
        f"{_BASE}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}


class ModelUnavailable(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def ensure_models(folder: Path) -> tuple[Path, Path]:
    for name, (url, expected) in MODELS.items():
        path = folder / name
        if path.exists() and _sha256(path) == expected:
            continue
        log.info("Downloading %s", name)
        partial = path.with_suffix(".part")
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
                response.raise_for_status()
                with partial.open("wb") as file:
                    for chunk in response.iter_bytes():
                        file.write(chunk)
        except httpx.HTTPError as error:
            partial.unlink(missing_ok=True)
            raise ModelUnavailable(
                f"Could not download {name}. Connect to the internet once, or put the file "
                f"in {folder} yourself. ({type(error).__name__})"
            ) from error
        if _sha256(partial) != expected:
            partial.unlink()
            raise ModelUnavailable(f"The downloaded {name} is not the published file.")
        os.replace(partial, path)
    detector, recogniser = (folder / name for name in MODELS)
    return detector, recogniser
