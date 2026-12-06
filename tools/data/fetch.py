"""Fetch the pinned archives. Both sources are verified against recorded SHA-256 hashes."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .net import download, fetch_bytes, sha256_file
from .sources import MVTEC, VISA

MAX_IMAGE_BYTES = 12_000_000
MAX_TREE_BYTES = 24_000_000


def fetch_visa(root: Path) -> Path:
    target = root / "downloads" / "visa" / "VisA_20220922.tar"
    download(VISA.url, target, VISA.sha256, VISA.size + 4096, timeout=120)
    return target


def mvtec_dir(root: Path) -> Path:
    return root / "downloads" / "mvtec-voxel51"


def fetch_mvtec(root: Path, categories: tuple[str, ...], workers: int = 6) -> Path:
    base = mvtec_dir(root)
    base.mkdir(parents=True, exist_ok=True)
    download(MVTEC.resolve + "samples.json", base / "samples.json", MVTEC.samples_sha256, 8_000_000)
    download(MVTEC.resolve + "license.txt", base / "license.txt", MVTEC.license_sha256, 100_000)
    hashes = _remote_hashes(base)
    samples = json.loads((base / "samples.json").read_bytes())["samples"]
    wanted: list[str] = []
    for sample in samples:
        if sample["category"]["label"] in categories:
            wanted.append(sample["filepath"])
            if mask := (sample.get("defect_mask") or {}).get("mask_path"):
                wanted.append(mask)

    def one(name: str) -> None:
        digest, size = hashes[name]
        download(MVTEC.resolve + name, base / name, digest, size + 1024)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, wanted))
    return base


def _remote_hashes(base: Path) -> dict[str, tuple[str, int]]:
    """Per-file SHA-256 and size that Hugging Face records for the pinned revision."""
    cache = base / "revision-files.json"
    if cache.is_file():
        listing = json.loads(cache.read_bytes())
    else:
        listing = json.loads(fetch_bytes(MVTEC.tree, MAX_TREE_BYTES, timeout=120))["siblings"]
        cache.write_text(json.dumps(listing), encoding="utf-8")
    return {item["rfilename"]: (item["lfs"]["sha256"], item["size"]) for item in listing if "lfs" in item}


__all__ = ["fetch_mvtec", "fetch_visa", "mvtec_dir", "sha256_file"]
