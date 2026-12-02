"""Fit anomaly models for one category on its normal training images only.

    python -m tools.fit visa pcb1
    python -m tools.fit mvtec bottle --models padim patchcore

Writes `artifacts/<dataset>-<category>/<model>.npz` and `manifest.json` (hashes, configuration, seed, library
versions). Requires `python -m tools.fit_backbone` to have been run once.
"""
import argparse
import json
import platform
import subprocess
from pathlib import Path
from time import perf_counter

import cv2 as cv
import numpy as np

from backend.inspection.common import ROOT, json_bytes
from backend.inspection.detection.artifacts import save_arrays
from backend.inspection.detection.backbone import OnnxBackbone, preprocess
from backend.inspection.detection.detectors import golden_to_arrays, padim_to_arrays, patchcore_to_arrays
from backend.inspection.detection.embedding import padim_embedding, patchcore_embedding
from backend.inspection.detection.padim import PadimAccumulator, choose_channels
from backend.inspection.detection.patchcore import PatchCore, greedy_coreset
from backend.inspection.detection.reference import make_golden
from backend.inspection.prepared import PreparedSet, Sample
from tools.data.prepare import SPLIT_DIR
from tools.data.sources import DATA_ROOT, SPLIT_SEED

ARTIFACTS = ROOT / "artifacts"
MODELS = {"padim": "padim-r18-v1", "patchcore": "patchcore-r18-v1", "reference": "reference-orb-v1"}
INPUT_SIZE, GRID, SIGMA = 256, 32, 4.0
PADIM_CHANNELS, PATCHCORE_IMAGES, CORESET_FRACTION = 100, 200, 0.10
BATCH = 16


def git_state() -> dict:
    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()
    return {"revision": run("rev-parse", "HEAD"), "dirty": bool(run("status", "--porcelain", "--", "backend", "tools"))}


def batches(data: PreparedSet, samples: list[Sample]):
    for start in range(0, len(samples), BATCH):
        yield [data.read_image(s) for s in samples[start:start + BATCH]]


def features_of(backbone: OnnxBackbone, images: list[np.ndarray]) -> list[np.ndarray]:
    return backbone.features(np.stack([preprocess(image, INPUT_SIZE) for image in images]))


def fit_padim(backbone: OnnxBackbone, data: PreparedSet, train: list[Sample]) -> tuple[dict, dict]:
    channels = choose_channels(448, PADIM_CHANNELS, SPLIT_SEED)
    accumulator = PadimAccumulator(GRID * GRID, len(channels))
    for images in batches(data, train):
        accumulator.update(padim_embedding(features_of(backbone, images), GRID)[:, :, channels])
    model = accumulator.finish(channels, GRID)
    config = {"input_size": INPUT_SIZE, "grid": GRID, "sigma": SIGMA, "channels": len(channels), "epsilon": 0.01,
              "seed": SPLIT_SEED, "trainImages": len(train)}
    return padim_to_arrays(model), config


def fit_patchcore(backbone: OnnxBackbone, data: PreparedSet, train: list[Sample]) -> tuple[dict, dict]:
    rng = np.random.default_rng(SPLIT_SEED)
    chosen = sorted(rng.choice(len(train), size=min(PATCHCORE_IMAGES, len(train)), replace=False).tolist())
    subset = [train[i] for i in chosen]
    parts = [patchcore_embedding(features_of(backbone, images), GRID) for images in batches(data, subset)]
    patches = np.concatenate(parts).reshape(-1, parts[0].shape[2])
    count = int(CORESET_FRACTION * patches.shape[0])
    selected = greedy_coreset(patches, count, SPLIT_SEED)
    model = PatchCore(np.ascontiguousarray(patches[selected]), GRID)
    config = {"input_size": INPUT_SIZE, "grid": GRID, "sigma": SIGMA, "seed": SPLIT_SEED, "trainImages": len(subset),
              "patches": int(patches.shape[0]), "bank": count, "coresetFraction": CORESET_FRACTION}
    return patchcore_to_arrays(model), config


def pick_golden(data: PreparedSet, train: list[Sample]) -> Sample:
    """The training image closest to all the others in a coarse grey thumbnail space (the medoid)."""
    rng = np.random.default_rng(SPLIT_SEED)
    pool = [train[i] for i in sorted(rng.choice(len(train), size=min(150, len(train)), replace=False).tolist())]
    thumbs = np.stack([cv.resize(cv.cvtColor(data.read_image(s), cv.COLOR_BGR2GRAY), (32, 32),
                                 interpolation=cv.INTER_AREA).astype(np.float32).ravel() for s in pool])
    distances = np.linalg.norm(thumbs[:, None] - thumbs[None], axis=2).sum(axis=1)
    return pool[int(distances.argmin())]


def fit_reference(data: PreparedSet, train: list[Sample]) -> tuple[dict, dict]:
    golden_sample = pick_golden(data, train)
    golden = make_golden(data.read_image(golden_sample))
    config = {"goldenImage": golden_sample.id, "keypoints": int(len(golden.points)), "seed": SPLIT_SEED}
    return golden_to_arrays(golden), config


def check_split(dataset: str, category: str, data: PreparedSet) -> None:
    frozen = json.loads((SPLIT_DIR / f"{dataset}-{category}.json").read_bytes())
    if frozen["manifestSha256"] != data.manifest_sha256:
        raise SystemExit("The prepared data does not match the frozen split record; run tools.data prepare again")


def fit_category(dataset: str, category: str, families: list[str], data_root: Path, out: Path) -> None:
    data = PreparedSet(data_root / "prepared" / dataset / category)
    check_split(dataset, category, data)
    train = [s for s in data.split("train") if not s.is_defect]
    backbone_record = json.loads((out / "backbone.json").read_bytes())
    backbone = OnnxBackbone(out / backbone_record["file"], backbone_record["sha256"])
    folder = out / f"{dataset}-{category}"
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes()) if manifest_path.is_file() else {"models": {}}
    for family in families:
        started = perf_counter()
        if family == "padim":
            arrays, config = fit_padim(backbone, data, train)
        elif family == "patchcore":
            arrays, config = fit_patchcore(backbone, data, train)
        else:
            arrays, config = fit_reference(data, train)
        version = MODELS[family]
        digest = save_arrays(folder / f"{version}.npz", arrays, config)
        seconds = round(perf_counter() - started, 1)
        manifest["models"][version] = {"family": family, "file": f"{version}.npz", "sha256": digest,
                                       "config": config, "fitSeconds": seconds}
        print(f"{dataset}-{category} {version}: {digest[:16]} in {seconds}s", flush=True)
    manifest.update({
        "schemaVersion": 1, "category": f"{dataset}-{category}", "dataset": dataset,
        "datasetCategory": category, "license": data.license, "dataManifestSha256": data.manifest_sha256,
        "trainImages": len(train),
        "backbone": {"file": backbone_record["file"], "sha256": backbone_record["sha256"]},
        "environment": {"python": platform.python_version(), "numpy": np.__version__, "opencv": cv.__version__,
                        "cpu": platform.processor(), "git": git_state()},
    })
    manifest_path.write_bytes(json_bytes(manifest))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", choices=("visa", "mvtec"))
    parser.add_argument("category")
    parser.add_argument("--models", nargs="+", choices=list(MODELS), default=list(MODELS))
    parser.add_argument("--data-root", type=Path, default=ROOT / DATA_ROOT)
    parser.add_argument("--out", type=Path, default=ARTIFACTS)
    args = parser.parse_args()
    fit_category(args.dataset, args.category, args.models, args.data_root, args.out)


if __name__ == "__main__":
    main()
