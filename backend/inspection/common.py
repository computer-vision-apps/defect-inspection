"""Small technical primitives shared by every module. No business rules live here."""
import hashlib
import json
from pathlib import Path

import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
Box = tuple[int, int, int, int]


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def png(image: np.ndarray) -> bytes:
    ok, buffer = cv.imencode(".png", image, [cv.IMWRITE_PNG_COMPRESSION, 3])
    if not ok:
        raise ValueError("PNG encoding failed")
    return buffer.tobytes()


def rect(image: np.ndarray, box: Box, color: tuple[int, int, int], thickness: int = -1) -> None:
    x, y, w, h = box
    cv.rectangle(image, (x, y), (x + w - 1, y + h - 1), color, thickness, cv.LINE_8)
