"""Image validation, fingerprinting, preservation and annotation."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .config import settings


class ImageRejected(Exception):
    """The image cannot be used. `message` is short and actionable."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.message, self.code = message, code


@dataclass
class DecodedImage:
    data: bytes
    array: np.ndarray  # BGR
    sha256: str
    dhash: str
    width: int
    height: int
    extension: str


def decode(data: bytes) -> DecodedImage:
    if not data:
        raise ImageRejected("No image received. Retake image.", "empty")
    if len(data) > settings.max_upload_bytes:
        raise ImageRejected("Image file is too large.", "too_large")
    array = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if array is None:
        raise ImageRejected("File is not a readable image.", "unreadable")
    height, width = array.shape[:2]
    ext = ".png" if data[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
    return DecodedImage(data, array, hashlib.sha256(data).hexdigest(), dhash(array), width, height, ext)


def dhash(array: np.ndarray, size: int = 8) -> str:
    """Perceptual difference hash: survives re-encoding and resizing."""
    gray = cv2.cvtColor(array, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (size + 1, size), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def quality(img: DecodedImage, strict: bool = True) -> dict[str, Any]:
    """Measure the image and reject it if it is unusable for counting."""
    gray = cv2.cvtColor(img.array, cv2.COLOR_BGR2GRAY)
    # Normalise sharpness to a ~1000px long side so the score is resolution independent.
    scale = 1000 / max(img.width, img.height)
    sample = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    sharpness = float(cv2.Laplacian(sample, cv2.CV_64F).var())
    brightness = float(gray.mean())
    metrics = {"sharpness": round(sharpness, 1), "brightness": round(brightness, 1),
               "width": img.width, "height": img.height}

    min_w, min_h = (settings.min_width, settings.min_height) if strict else (320, 240)
    long_side, short_side = max(img.width, img.height), min(img.width, img.height)
    if long_side < max(min_w, min_h) or short_side < min(min_w, min_h):
        raise ImageRejected("Image resolution is too low. Retake image.", "low_resolution")
    if brightness < settings.dark_threshold:
        raise ImageRejected("Image is too dark. Retake image.", "too_dark")
    if brightness > settings.bright_threshold:
        raise ImageRejected("Image is overexposed. Retake image.", "too_bright")
    if strict and sharpness < settings.blur_threshold:
        raise ImageRejected("Image is blurry. Retake image.", "blurry")
    return metrics


def store(img: DecodedImage, session_id: int, purpose: str) -> Path:
    """Preserve the original bytes untouched, named by content hash."""
    folder = settings.image_dir / str(session_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{purpose}_{img.sha256[:20]}{img.extension}"
    path.write_bytes(img.data)
    return path


def annotate(source: Path, detections: list[dict], names: dict[str, str], low_conf: float) -> Path:
    """Draw detections on a copy of the original. The original is never modified."""
    array = cv2.imdecode(np.fromfile(str(source), np.uint8), cv2.IMREAD_COLOR)
    thickness = max(2, round(max(array.shape[:2]) / 500))
    font_scale = max(0.5, max(array.shape[:2]) / 1600)
    for det in detections:
        x1, y1, x2, y2 = (int(round(v)) for v in (det["x1"], det["y1"], det["x2"], det["y2"]))
        uncertain = det["confidence"] < low_conf
        color = (0, 170, 255) if uncertain else (136, 148, 13)  # amber / teal (BGR)
        cv2.rectangle(array, (x1, y1), (x2, y2), color, thickness)
        single = len({d["product_id"] for d in detections}) == 1
        label = (f"{det['confidence']:.2f}" if single
                 else f"{names.get(det['product_id'], det['product_id'])} {det['confidence']:.2f}")
        (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
        if tw > (x2 - x1) * 1.6:  # small, crowded boxes: confidence only
            label = f"{det['confidence']:.2f}"
            (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
        top = max(0, y1 - th - base - 4)
        cv2.rectangle(array, (x1, top), (x1 + tw + 6, top + th + base + 4), color, -1)
        cv2.putText(array, label, (x1 + 3, top + th + 2), cv2.FONT_HERSHEY_SIMPLEX,
                    font_scale, (255, 255, 255), 1, cv2.LINE_AA)
    out = source.with_name(source.stem + "_annotated.jpg")
    ok, buf = cv2.imencode(".jpg", array, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise RuntimeError("Could not write annotated image")
    out.write_bytes(buf.tobytes())
    return out
