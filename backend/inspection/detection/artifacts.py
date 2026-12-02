"""Fitted-model files: plain arrays plus a JSON config, no pickle, with a SHA-256 check before anything is parsed.

The format is an ordinary `.npz` archive (a zip of `.npy` arrays) written with fixed timestamps, so the same
arrays always produce the same bytes and therefore the same hash.
"""
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

from ..common import digest

MAX_ARTIFACT_BYTES = 512 * 1024 * 1024
CONFIG_KEY = "config"
FIXED_TIME = (2020, 1, 1, 0, 0, 0)


def save_arrays(path: Path, arrays: dict[str, np.ndarray], config: dict[str, Any]) -> str:
    """Write the arrays and config atomically and return the SHA-256 of the file."""
    members = {**arrays, CONFIG_KEY: np.frombuffer(json.dumps(config, sort_keys=True).encode(), dtype=np.uint8)}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for name in sorted(members):
            info = zipfile.ZipInfo(name + ".npy", FIXED_TIME)
            with archive.open(info, "w", force_zip64=True) as stream:
                np.lib.format.write_array(stream, np.ascontiguousarray(members[name]), allow_pickle=False)
    raw = buffer.getvalue()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(raw)
    temporary.replace(path)
    return digest(raw)


def load_arrays(path: Path, expected_sha256: str) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Verify the hash of the whole file, then read the arrays without allowing pickled objects."""
    if path.stat().st_size > MAX_ARTIFACT_BYTES:
        raise ValueError("Model artifact is larger than the allowed size")
    raw = path.read_bytes()
    if digest(raw) != expected_sha256:
        raise ValueError(f"{path.name} does not match its recorded SHA-256")
    with np.load(io.BytesIO(raw), allow_pickle=False) as archive:
        arrays = {name: archive[name] for name in archive.files if name != CONFIG_KEY}
        config = json.loads(archive[CONFIG_KEY].tobytes().decode("utf-8"))
    return arrays, config
