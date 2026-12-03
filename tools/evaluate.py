"""Evaluate every fitted model of one category on the frozen test split, at its saved default policy.

    python -m tools.evaluate visa pcb1 --cpu "AMD Ryzen 7 7840HS" --threads 0

Run this after `tools.fit` and `tools.calibrate`. It reads the test images once and writes
`evidence/real/<dataset>-<category>.json` with image and pixel AUROC, the false accepts and false rejects at the
saved thresholds (with denominators), per-defect-type recall, CPU latency and memory.
"""
import argparse
import json
import platform
from datetime import UTC, datetime
from pathlib import Path

import cv2 as cv
import numpy as np
import onnxruntime as ort

from backend.inspection import policy, ranking
from backend.inspection.categories import ARTIFACTS, Artifacts
from backend.inspection.common import ROOT, json_bytes
from backend.inspection.prepared import PreparedSet
from backend.inspection.vision import DEFECT, PASS, REVIEW, classify
from tools.data.prepare import SPLIT_DIR
from tools.data.sources import DATA_ROOT
from tools.resources import peak_working_set_mib
from tools.scoring import STANDARD, Scored, score_samples

REPORTS = ROOT / "evidence" / "real"


def by_defect(rows: list[Scored], low: float, high: float) -> dict:
    """How each kind of defect was handled. "Flagged" means defect candidate; "caught" also counts review."""
    table: dict[str, dict[str, int]] = {}
    for row in rows:
        if not row.sample.is_defect:
            continue
        entry = table.setdefault(row.sample.primary_defect or "unknown",
                                 {"images": 0, PASS: 0, REVIEW: 0, DEFECT: 0})
        entry["images"] += 1
        entry[classify(row.score, low, high)] += 1
    return {name: {"images": e["images"], "passed": e[PASS], "review": e[REVIEW], "flagged": e[DEFECT],
                   "flaggedRecall": e[DEFECT] / e["images"], "caughtRecall": (e[DEFECT] + e[REVIEW]) / e["images"]}
            for name, e in sorted(table.items())}


def pixel_auroc(eligible: list[tuple[bool, np.ndarray, np.ndarray]]) -> float | None:
    if not eligible:
        return None
    _, maps, masks = zip(*eligible, strict=True)
    return ranking.auroc(np.concatenate([heat.ravel() for heat in maps]),
                         np.concatenate([mask.ravel() for mask in masks]))


def latency(rows: list[Scored]) -> dict:
    values = np.array([r.latency_ms for r in rows])
    return {"p50Ms": float(np.percentile(values, 50)), "p95Ms": float(np.percentile(values, 95)),
            "images": len(rows), "inputSize": STANDARD}


def evaluate_model(scored: list[Scored], default: dict) -> dict:
    low, high = default["low"], default["high"]
    scores = [r.score for r in scored]
    flags = [r.sample.is_defect for r in scored]
    usable = [(r.score, r.sample.is_defect) for r in scored if r.score is not None]
    eligible = [(r.sample.is_defect, r.standard_map, r.standard_mask) for r in scored
                if r.standard_map is not None and r.standard_mask is not None]
    scored_defects = sum(defect for _, defect in usable)
    pixel_masks = sum(defect for defect, _, _ in eligible)
    return {
        "imageAuroc": ranking.auroc(np.array([s for s, _ in usable]), np.array([d for _, d in usable])),
        "pixelAuroc": pixel_auroc(eligible),
        "unscored": len(scored) - len(usable),
        "scoreCoverage": {"defective": scored_defects, "good": len(usable) - scored_defects,
                          "pixelMasks": pixel_masks, "pixelGood": len(eligible) - pixel_masks},
        "policy": {"version": 1, "low": low, "high": high, "source": "validation split"},
        "operatingPoint": policy.count(scores, flags, low, high).as_dict(),
        "byDefect": by_defect(scored, low, high),
        "latency": latency(scored),
        "images": [{"id": r.sample.id, "label": r.sample.label, "defectType": r.sample.primary_defect,
                    "score": r.score, "candidate": classify(r.score, low, high), "reason": r.reason,
                    "alignment": None if r.alignment is None else {
                        "status": r.alignment.status, "matches": r.alignment.matches,
                        "inliers": r.alignment.inliers}} for r in scored],
    }


def evaluate(dataset: str, category: str, args: argparse.Namespace) -> dict:
    data = PreparedSet(args.data_root / "prepared" / dataset / category)
    frozen = json.loads((SPLIT_DIR / f"{dataset}-{category}.json").read_bytes())
    test = sorted(data.split("test"), key=lambda s: s.id)
    if [s.id for s in test] != frozen["testIds"] or data.manifest_sha256 != frozen["manifestSha256"]:
        raise SystemExit("The prepared test split differs from the frozen split record")
    library = Artifacts(args.artifacts, threads=args.threads)
    record = library.categories[f"{dataset}-{category}"]
    validation = json.loads((record.directory / "validation.json").read_bytes())
    if validation["dataManifestSha256"] != data.manifest_sha256:
        raise SystemExit("validation.json was calibrated on different data; run tools.calibrate again")
    models, skipped = {}, {}
    for version, entry in record.models.items():
        default = validation["models"][version]["default"]
        if default is None:
            print(f"{record.id} {version}: skipped, it has no policy because no validation photo could be scored")
            skipped[version] = {"family": entry.family, "reason": "no_validation_policy"}
            continue
        scored = score_samples(library.detector(record.id, version), data, test, keep_maps=True)
        result = evaluate_model(scored, default)
        result.update({"family": entry.family, "artifactSha256": entry.sha256})
        models[version] = result
        op = result["operatingPoint"]
        print(f"{record.id} {version}: AUROC {result['imageAuroc']} pixel {result['pixelAuroc']} "
              f"FA {op['falseAccepts']}/{op['defective']} FR {op['falseRejects']}/{op['good']} "
              f"review {op['reviewRequired']}/{op['total']} p50 {result['latency']['p50Ms']:.0f} ms")
    report = {
        "schemaVersion": 1, "category": record.id, "dataset": dataset, "datasetCategory": category,
        "license": data.license, "evaluatedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        "dataManifestSha256": data.manifest_sha256, "testImages": len(test),
        "trainImages": record.trained_images, "validationImages": len(validation["images"]),
        "environment": {"cpu": args.cpu, "python": platform.python_version(), "onnxruntime": ort.__version__,
                        "numpy": np.__version__, "opencv": cv.__version__, "onnxThreads": args.threads,
                        "peakWorkingSetMiB": peak_working_set_mib()},
        "models": models, "skippedModels": skipped,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / f"{record.id}.json").write_bytes(json_bytes(report))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", choices=("visa", "mvtec"))
    parser.add_argument("category")
    parser.add_argument("--data-root", type=Path, default=ROOT / DATA_ROOT)
    parser.add_argument("--artifacts", type=Path, default=ARTIFACTS)
    parser.add_argument("--cpu", default=platform.processor())
    parser.add_argument("--threads", type=int, default=0, help="ONNX Runtime threads; 0 lets it choose")
    parser.add_argument("--output-dir", type=Path, default=REPORTS, help="write replays outside the checked-in reports")
    args = parser.parse_args()
    evaluate(args.dataset, args.category, args)


if __name__ == "__main__":
    main()
