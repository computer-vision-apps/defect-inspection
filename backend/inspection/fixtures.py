"""Deterministic synthetic photographs and immutable ground truth."""
import hashlib
import json
from pathlib import Path
from typing import TypedDict

import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / ".local" / "fixtures-v1"
WIDTH, HEIGHT = 320, 224
SEED = 6081
SIZE = (WIDTH, HEIGHT)
Box = tuple[int, int, int, int]
ANCHORS = np.float32([(48, 45), (272, 45), (48, 179), (272, 179)])
REGIONS: dict[str, Box] = {
    "NW": (66, 57, 85, 50), "NE": (169, 57, 85, 50),
    "SW": (66, 117, 85, 50), "SE": (169, 117, 85, 50),
}
LABELS = ("acceptable", "missing_insert", "surface_damage")
BATCHES = {
    "B01": ("train", "ordinary"), "B02": ("train", "pattern"),
    "B03": ("train", "glare"), "B04": ("train", "ordinary"),
    "B05": ("validation", "pattern"), "B06": ("validation", "glare"),
    "B07": ("test", "glare"), "B08": ("test", "pattern"),
}
DEMO_IDS = ("B05-P01-V1", "B05-P02-V1")
RIGHTS = "Original procedural fixture v1. Local inspection, training and evaluation permitted."
PATTERN_INK = (78, 114, 104)


class Asset(TypedDict):
    id: str
    objectId: str
    batch: str
    split: str
    view: int
    condition: str
    label: str
    region: str | None
    box: Box | None
    sha256: str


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


def reference() -> np.ndarray:
    image = np.full((HEIGHT, WIDTH, 3), (27, 29, 32), dtype=np.uint8)
    rect(image, (36, 35, 251, 161), (17, 19, 23))
    rect(image, (35, 32, 250, 160), (79, 83, 87))
    rect(image, (38, 35, 244, 154), (46, 52, 57))
    rect(image, (56, 49, 208, 126), (38, 42, 46))
    for x, y, w, h in REGIONS.values():
        rect(image, (x, y, w, h), (72, 79, 83), 2)
        rect(image, (x + 5, y + 4, w - 10, h - 8), (135, 168, 159))
        rect(image, (x + 8, y + 7, w - 16, h - 14), (156, 188, 174))
        cv.line(image, (x + 11, y + 12), (x + w - 12, y + 12), (176, 204, 191), 1)
    for x, y in ANCHORS.astype(int):
        cv.circle(image, (int(x), int(y)), 4, (28, 148, 252), -1)
    cv.putText(image, "Q / 04", (63, 185), cv.FONT_HERSHEY_SIMPLEX, .29, (151, 157, 163), 1, cv.LINE_AA)
    return image


def mark(image: np.ndarray, region: str, label: str, subtle: bool) -> Box | None:
    x, y, w, h = REGIONS[region]
    if label == "missing_insert":
        box = (x + 5, y + 4, w - 10, h - 8)
        rect(image, box, (64, 70, 74))
        rect(image, (x + 10, y + 9, w - 20, h - 18), (48, 54, 58), 1)
        return box
    if label == "surface_damage":
        d = 16 if subtle else 54
        cv.line(image, (x + 22, y + 17), (x + 53, y + 33), (156 - d, 188 - d, 174 - d), 2, cv.LINE_AA)
        return (x + 20, y + 15, 36, 21)
    return None


def finish(image: np.ndarray, condition: str, region: str) -> None:
    x, y, w, h = REGIONS[region]
    if condition == "pattern":
        for step in range(5):
            cv.line(image, (x + 16 + 10 * step, y + 15), (x + 23 + 10 * step, y + 34), PATTERN_INK, 3)
    if condition == "glare":
        cv.ellipse(image, (x + w // 2, y + h // 2), (32, 15), 18, 0, 360, (223, 246, 247), -1)


def render_view(image: np.ndarray, rng: np.random.Generator, batch: str, object_no: int, view: int) -> np.ndarray:
    affine = cv.getRotationMatrix2D((160, 112), float(rng.uniform(-4, 4)), float(rng.uniform(.98, 1.02)))
    affine[:, 2] += rng.integers(-6, 7, size=2)
    photo = cv.warpAffine(image, affine, SIZE, borderValue=(27, 29, 32)).astype(np.float32)
    photo += float(rng.uniform(-9, 9)) + rng.normal(0, 1.4, (HEIGHT, WIDTH, 1))
    photo += np.linspace(-5, 5, WIDTH)[None, :, None]
    frame = np.uint8(photo.clip(0, 255))
    if batch == "B07" and object_no in (4, 7) and view == 2:
        frame[:, :78] = 26
    if batch == "B08" and object_no == 8 and view == 2:
        frame = cv.GaussianBlur(frame, (13, 13), 4)
    return frame


def generate(directory: Path = DATA) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    assets: list[Asset] = []
    for batch_no, (batch, (split, theme)) in enumerate(BATCHES.items(), 1):
        for index in range(1, 13):
            label = LABELS[1] if index in (2, 8) else LABELS[2] if index in (4, 10) else LABELS[0]
            condition = theme if index in (1, 3, 4, 6, 9, 10, 11) else "ordinary"
            region = tuple(REGIONS)[(index + batch_no) % len(REGIONS)]
            canonical = reference()
            # Per-item finish, distinct serial and camera views simulate physical identities.
            surface_rng = np.random.default_rng([SEED, batch_no, index, 0])
            for x, y, w, h in REGIONS.values():
                inset = canonical[y+7:y+h-7, x+8:x+w-8]
                inset[:] = np.uint8((inset.astype(np.int16) + surface_rng.integers(-5, 6, size=3)).clip(0, 255))
            cv.putText(canonical, f"{batch}.{index:02}", (218, 185), cv.FONT_HERSHEY_SIMPLEX,
                       .28, (166, 172, 178), 1, cv.LINE_AA)
            if split == "test" and condition == "pattern" and label == "acceptable":
                x, y, w, h = REGIONS[region]
                rect(canonical, (x + 8, y + 7, w - 16, h - 14), (96, 127, 116))
            finish(canonical, condition, region if label == "acceptable" else tuple(REGIONS)[(index + batch_no + 1) % 4])
            box = mark(canonical, region, label, split == "test" and index == 10)
            object_id = f"{batch}-P{index:02}"
            for view in (1, 2):
                name = f"{object_id}-V{view}"
                rng = np.random.default_rng([SEED, batch_no, index, view])
                encoded = png(render_view(canonical, rng, batch, index, view))
                (directory / f"{name}.png").write_bytes(encoded)
                assets.append(Asset(id=name, objectId=object_id, batch=batch, split=split, view=view,
                                    condition=condition, label=label, region=region if box else None,
                                    box=box, sha256=digest(encoded)))
    manifest = json_bytes({"version": "tray-v1", "rights": RIGHTS, "seed": SEED, "size": SIZE, "assets": assets})
    (directory / "manifest.json").write_bytes(manifest)
    return digest(manifest)


def load_dataset(directory: Path = DATA) -> tuple[dict[str, Asset], str]:
    raw = (directory / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    if manifest["version"] != "tray-v1" or len(manifest["assets"]) != 192:
        raise ValueError("Unexpected fixture manifest")
    return {asset["id"]: asset for asset in manifest["assets"]}, digest(raw)


def read_photo(asset: Asset, directory: Path = DATA) -> np.ndarray:
    # Catalog media only. Verify byte budget and digest before entering native code.
    with (directory / f"{asset['id']}.png").open("rb") as stream:
        raw = stream.read(262_145)
    if len(raw) > 262_144 or digest(raw) != asset["sha256"]:
        raise ValueError("Fixture integrity check failed")
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:24] != b"IHDR" + WIDTH.to_bytes(4, "big") + HEIGHT.to_bytes(4, "big"):
        raise ValueError("Unexpected PNG dimensions or format")
    image = cv.imdecode(np.frombuffer(raw, np.uint8), cv.IMREAD_COLOR)
    if image is None or image.shape != (HEIGHT, WIDTH, 3):
        raise ValueError("Fixture decode failed")
    return image
