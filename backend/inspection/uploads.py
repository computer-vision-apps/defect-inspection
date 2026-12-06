"""Uploaded photos: format and size checks before decoding, and per-owner storage with hard limits.

Only PNG and JPEG are accepted, one photo per request, as the raw request body. The byte limit is enforced while the
body streams in (see `boundary.py`). Here the header is read for the image size before any decoder touches the data.
"""
import re
import struct
from dataclasses import dataclass
from uuid import uuid4

import cv2 as cv
import numpy as np

from .common import digest
from .store import Denied, Store, now

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SOF_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})
MIN_SIDE = 32
MAX_PIXELS = 16_000_000
UPLOAD_ID = re.compile(r"u-[0-9a-f]{32}")
CONTENT_TYPES = {"image/jpeg": "jpeg", "image/png": "png"}


@dataclass(frozen=True)
class ImageInfo:
    kind: str
    width: int
    height: int


def sniff(data: bytes) -> ImageInfo:
    """Format and pixel size from the file header. Raises Denied for anything else."""
    if data.startswith(PNG_SIGNATURE) and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        return _bounded(ImageInfo("png", width, height))
    if data[:3] == b"\xff\xd8\xff":
        return _bounded(_jpeg_size(data))
    raise Denied(415, "unsupported_image")


def _jpeg_size(data: bytes) -> ImageInfo:
    position = 2
    for _ in range(512):  # a valid file reaches its frame header within a few segments
        while position < len(data) and data[position] != 0xFF:
            position += 1
        while position < len(data) and data[position] == 0xFF:
            position += 1
        if position + 2 > len(data):
            break
        marker = data[position]
        position += 1
        if marker in SOF_MARKERS:
            if position + 7 > len(data):
                break
            height, width = struct.unpack(">HH", data[position + 3:position + 7])
            return ImageInfo("jpeg", width, height)
        if marker in {0xDA, 0xD9}:  # start of scan or end of image without a frame header
            break
        if 0xD0 <= marker <= 0xD8 or marker in (0x01, 0x00):
            continue
        if position + 2 > len(data):  # the segment length is cut off
            break
        position += struct.unpack(">H", data[position:position + 2])[0]
    raise Denied(415, "unsupported_image")


def _bounded(info: ImageInfo) -> ImageInfo:
    if min(info.width, info.height) < MIN_SIDE:
        raise Denied(422, "image_too_small")
    if info.width * info.height > MAX_PIXELS:
        raise Denied(413, "image_too_large")
    return info


def decode(data: bytes) -> np.ndarray:
    """Decode a photo that already passed `sniff`. The EXIF rotation is applied, as phones expect."""
    image = cv.imdecode(np.frombuffer(data, np.uint8), cv.IMREAD_COLOR)
    if image is None:
        raise Denied(415, "unsupported_image")
    return image


class UploadStore:
    def __init__(self, store: Store, max_count: int = 48, max_bytes: int = 200 * 1024 * 1024,
                 max_total: int = 2000):
        self.store, self.max_count, self.max_bytes, self.max_total = store, max_count, max_bytes, max_total

    def add(self, owner: str, name: str, data: bytes) -> dict:
        info = sniff(data)
        image = decode(data)
        height, width = image.shape[:2]
        if width * height > MAX_PIXELS:
            raise Denied(413, "image_too_large")
        upload_id = "u-" + uuid4().hex
        with self.store.connection(write=True) as db:
            used, size = db.execute("SELECT count(*), coalesce(sum(size), 0) FROM uploads WHERE owner=?",
                                    (owner,)).fetchone()
            if used >= self.max_count or size + len(data) > self.max_bytes:
                raise Denied(429, "upload_limit")
            if db.execute("SELECT count(*) FROM uploads").fetchone()[0] >= self.max_total:
                raise Denied(429, "upload_capacity")
            created = now()
            db.execute("INSERT INTO uploads VALUES (?,?,?,?,?,?,?,?,?)",
                       (upload_id, owner, name, digest(data), data, len(data), width, height, created))
        return {"id": upload_id, "name": name, "kind": info.kind, "size": len(data), "width": width,
                "height": height, "createdAt": created}

    def list(self, owner: str) -> list[dict]:
        with self.store.connection() as db:
            rows = db.execute("""SELECT id, name, size, width, height, created_at AS createdAt FROM uploads
                                 WHERE owner=? ORDER BY created_at, id""", (owner,))
            return [dict(row) for row in rows]

    def content(self, owner: str, upload_id: str) -> tuple[str, bytes]:
        with self.store.connection() as db:
            row = db.execute("SELECT name, content FROM uploads WHERE id=? AND owner=?", (upload_id, owner)).fetchone()
        if row is None:
            raise Denied(404, "upload_not_found")
        return row["name"], bytes(row["content"])

    def exists(self, owner: str, upload_id: str) -> bool:
        with self.store.connection() as db:
            return db.execute("SELECT 1 FROM uploads WHERE id=? AND owner=?", (upload_id, owner)).fetchone() is not None

    def delete(self, owner: str, upload_id: str) -> None:
        with self.store.connection(write=True) as db:
            if db.execute("DELETE FROM uploads WHERE id=? AND owner=?", (upload_id, owner)).rowcount == 0:
                raise Denied(404, "upload_not_found")
