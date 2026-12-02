"""Turn a verified download into one folder per category with a hashed manifest and a frozen split."""
import csv
import hashlib
import io
import json
import tarfile
from pathlib import Path
from typing import Any

import cv2 as cv
import numpy as np

from backend.inspection.common import ROOT, json_bytes

from .fetch import mvtec_dir
from .sources import MVTEC, SPLIT_SEED, VALIDATION_SHARE, VISA, VISA_CLASSES
from .split import carve_validation

MAX_MEMBER_BYTES = 25_000_000
MAX_PIXELS = 16_000_000
SPLIT_DIR = ROOT / "evidence" / "data"


def decode(raw: bytes, flags: int = cv.IMREAD_COLOR) -> np.ndarray:
    image = cv.imdecode(np.frombuffer(raw, np.uint8), flags)
    if image is None or image.shape[0] * image.shape[1] > MAX_PIXELS:
        raise ValueError("Image failed to decode or exceeds the pixel bound")
    return image


def _entry(item_id: str, official: str, label: str, *, source: str, image: bytes, mask: bytes | None,
           classes: dict[int, str] | None) -> dict[str, Any]:
    picture = decode(image)
    height, width = picture.shape[:2]
    types: list[str] = []
    primary = None
    if mask is not None:
        layer = decode(mask, cv.IMREAD_UNCHANGED)
        if layer.shape[:2] != (height, width):
            raise ValueError(f"Mask size differs from image size for {item_id}")
        if classes:
            counts = {classes[v]: int((layer == v).sum()) for v in np.unique(layer).tolist() if v in classes}
            types = sorted(counts, key=lambda name: -counts[name])
            primary = types[0] if types else None
    return {"id": item_id, "official": official, "label": label, "defectTypes": types, "primaryDefect": primary,
            "source": source, "sha256": hashlib.sha256(image).hexdigest(), "width": width, "height": height,
            "_image": image, "_mask": mask}


def visa_items(tar_path: Path, category: str) -> list[dict[str, Any]]:
    classes = VISA_CLASSES[category]
    items = []
    with tarfile.open(tar_path) as archive:
        def read(name: str) -> bytes:
            member = archive.getmember(name)
            stream = archive.extractfile(member)
            if not member.isfile() or member.size > MAX_MEMBER_BYTES or stream is None:
                raise ValueError(f"Unexpected archive member {name}")
            return stream.read()
        rows = csv.DictReader(io.StringIO(read("split_csv/1cls.csv").decode("utf-8")))
        for row in rows:
            if row["object"] != category:
                continue
            anomaly = row["label"] == "anomaly"
            item_id = f"{category}-{'a' if anomaly else 'n'}{Path(row['image']).stem}"
            mask = read(row["mask"]) if anomaly else None
            items.append(_entry(item_id, row["split"], "defect" if anomaly else "good", source=row["image"],
                                image=read(row["image"]), mask=mask, classes=classes))
    return items


def mvtec_items(category: str, root: Path) -> list[dict[str, Any]]:
    base = mvtec_dir(root)
    samples = [s for s in json.loads((base / "samples.json").read_bytes())["samples"]
               if s["category"]["label"] == category]
    raw = []
    for sample in samples:
        image = (base / sample["filepath"]).read_bytes()
        mask_path = (sample.get("defect_mask") or {}).get("mask_path")
        raw.append((sample["defect"]["label"], hashlib.sha256(image).hexdigest(), sample, image,
                    (base / mask_path).read_bytes() if mask_path else None))
    items = []
    counters: dict[str, int] = {}
    for defect, _digest, sample, image, mask in sorted(raw, key=lambda r: (r[0], r[1])):
        counters[defect] = counters.get(defect, 0) + 1
        item = _entry(f"{category}-{defect}-{counters[defect]:03d}", sample["split"],
                      "good" if defect == "good" else "defect", source=sample["filepath"], image=image,
                      mask=mask, classes=None)
        if defect != "good":
            item["defectTypes"], item["primaryDefect"] = [defect], defect
        items.append(item)
    return items


def prepare(dataset: str, category: str, root: Path, tar_path: Path | None = None) -> dict[str, Any]:
    """Write `<root>/prepared/<dataset>/<category>/` and the frozen split list; return the manifest."""
    if dataset == "visa":
        if tar_path is None:
            raise ValueError("The VisA archive path is required")
        items = visa_items(tar_path, category)
    else:
        items = mvtec_items(category, root)
    assignment = carve_validation([item for item in items if item["official"] == "test"])
    out = root / "prepared" / dataset / category
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "masks").mkdir(parents=True, exist_ok=True)
    entries = []
    suffix = ".jpg" if dataset == "visa" else ".png"
    for item in sorted(items, key=lambda value: value["id"]):
        (out / "images" / (item["id"] + suffix)).write_bytes(item.pop("_image"))
        mask = item.pop("_mask")
        if mask is not None:
            (out / "masks" / (item["id"] + ".png")).write_bytes(mask)
        item["image"] = f"images/{item['id']}{suffix}"
        item["mask"] = f"masks/{item['id']}.png" if mask is not None else None
        item["split"] = "train" if item["official"] == "train" else assignment[item["id"]]
        entries.append(item)
    manifest = {"schemaVersion": 1, "dataset": dataset, "category": category, "seed": SPLIT_SEED,
                "license": VISA.license if dataset == "visa" else MVTEC.license, "items": entries}
    raw = json_bytes(manifest)
    (out / "manifest.json").write_bytes(raw)
    summary = freeze_split(manifest, hashlib.sha256(raw).hexdigest())
    return {**manifest, "manifestSha256": summary["manifestSha256"], "audit": summary["audit"],
            "counts": summary["counts"]}


def audit(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Exact-duplicate check across splits. The datasets give no part identifiers, so each image is one item."""
    owners: dict[str, set[str]] = {}
    for entry in entries:
        owners.setdefault(entry["sha256"], set()).add(entry["split"])
    return {"identicalImagesAcrossSplits": sum(len(splits) > 1 for splits in owners.values()),
            "distinctImages": len(owners), "images": len(entries)}


def freeze_split(manifest: dict[str, Any], manifest_hash: str) -> dict[str, Any]:
    entries = manifest["items"]
    summary = {
        "schemaVersion": 1, "dataset": manifest["dataset"], "category": manifest["category"],
        "seed": SPLIT_SEED, "validationShare": VALIDATION_SHARE, "manifestSha256": manifest_hash,
        "counts": {name: {"good": sum(e["split"] == name and e["label"] == "good" for e in entries),
                          "defect": sum(e["split"] == name and e["label"] == "defect" for e in entries)}
                   for name in ("train", "val", "test")},
        "validationIds": sorted(e["id"] for e in entries if e["split"] == "val"),
        "testIds": sorted(e["id"] for e in entries if e["split"] == "test"),
        "audit": audit(entries),
    }
    SPLIT_DIR.mkdir(parents=True, exist_ok=True)
    path = SPLIT_DIR / f"{manifest['dataset']}-{manifest['category']}.json"
    if path.is_file():
        frozen = json.loads(path.read_bytes())
        for key in ("validationIds", "testIds", "manifestSha256"):
            if frozen[key] != summary[key]:
                raise ValueError(f"{path.name} is frozen and {key} would change; investigate before overwriting")
    else:
        path.write_bytes(json_bytes(summary))
    return summary
