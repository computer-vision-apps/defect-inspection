"""Offline CLI: generate, prove the initial baseline, freeze calibration, then evaluate."""
import argparse
import platform
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, process_time

import cv2 as cv
import numpy as np

from backend.inspection.common import ROOT, digest, json_bytes
from backend.inspection.metrics import localization, objects, tally, threshold_options
from backend.inspection.synthetic.models import EVIDENCE, MODEL_VERSIONS, load_models
from backend.inspection.synthetic.pipeline import (
    FEATURES,
    Adapter,
    ReferenceDifference,
    RegionalLogistic,
    observe,
    predict,
    sigmoid,
)
from backend.inspection.synthetic.tray import DEMO_IDS, SEED, generate, load_dataset, read_photo
from backend.inspection.vision import DEFECT, PASS
from tools.resources import peak_working_set_mib


def rows_for(assets, adapter: Adapter, thresholds: tuple[float, float]) -> list[dict]:
    rows = []
    for asset in assets:
        start = perf_counter()
        result = predict(observe(read_photo(asset)), adapter, thresholds)
        elapsed = (perf_counter() - start) * 1000
        proposal = next((r for r in result["regions"] if r["name"] == result["topRegion"]), None)
        box = proposal["box"] if proposal and proposal["hasComponent"] and result["candidate"] != PASS else None
        rows.append({**asset, "candidate": result["candidate"], "score": result["score"],
                     "predictedBox": box, "reason": result["reason"], "topRegion": result["topRegion"],
                     "latencyMs": elapsed})
    return rows


def initial() -> None:
    catalog, _ = load_dataset()
    adapter = ReferenceDifference()
    fixtures = [catalog[asset_id] for asset_id in DEMO_IDS]
    cases = []
    for asset in fixtures:
        result = predict(observe(read_photo(asset)), adapter, (.075, .10))
        cases.append({"id": asset["id"], "label": asset["label"], **result})
    print(json_bytes({"cases": cases, "counts": tally(cases)}).decode())


def fit(train) -> tuple[RegionalLogistic, dict]:
    features, targets = [], []
    for asset in train:
        for region in observe(read_photo(asset)).regions:
            features.append(region.features)
            targets.append(float(asset["region"] == region.name))
    x, y = np.asarray(features), np.asarray(targets)
    center = x.mean(axis=0)
    scale = x.std(axis=0).clip(.001)
    x = (x-center)/scale
    positives = int(y.sum())
    costs = np.where(y == 1, len(y)/(2*positives), len(y)/(2*(len(y)-positives)))
    weights, bias = np.zeros(x.shape[1]), 0.
    for _ in range(650):
        residual = (sigmoid(x @ weights + bias)-y)*costs
        weights -= .18*((x.T @ residual)/len(x) + .025*weights)
        bias -= .18*residual.mean()
    learned = {"mean": center.tolist(), "scale": scale.tolist(), "weights": weights.tolist(), "bias": float(bias)}
    return RegionalLogistic(center, scale, weights, bias), {**learned, "trainingRegions": len(y),
                                                            "positiveRegions": positives}


def source_hashes() -> dict:
    paths = ["backend/inspection/common.py", "backend/inspection/synthetic/tray.py",
             "backend/inspection/synthetic/pipeline.py", "backend/inspection/synthetic/models.py",
             "backend/inspection/vision.py", "backend/inspection/metrics.py", "tools/experiment.py",
             "tools/resources.py"]
    return {path: digest((ROOT / path).read_bytes().replace(b"\r\n", b"\n")) for path in paths}


def train(output: Path) -> None:
    catalog, dataset_hash = load_dataset()
    train_rows = [a for a in catalog.values() if a["split"] == "train"]
    validation = [a for a in catalog.values() if a["split"] == "validation"]
    learned, weights = fit(train_rows)
    models = {}
    adapters: tuple[Adapter, Adapter] = (ReferenceDifference(), learned)
    for version, adapter, artifact in zip(MODEL_VERSIONS, adapters, ({}, weights), strict=True):
        selected, choices = threshold_options(rows_for(validation, adapter, (.5, .5)))
        models[version] = {**artifact, "thresholds": [selected["low"], selected["high"]], "tradeoffs": choices}
    result = {"schemaVersion": 1, "datasetSha256": dataset_hash, "features": FEATURES, "seed": SEED,
              "trainBatches": sorted({a["batch"] for a in train_rows}),
              "validationBatches": sorted({a["batch"] for a in validation}),
              "numpy": np.__version__, "opencv": cv.__version__, "sourceSha256": source_hashes(), "models": models}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(json_bytes(result))
    print(f"Frozen calibration {digest(output.read_bytes())} in {output}")


def examples(rows: list[dict]) -> list[dict]:
    def kind(row: dict) -> str | None:
        if row["candidate"] == PASS and row["label"] != "acceptable":
            return "false_accept"
        if row["candidate"] == DEFECT and row["label"] == "acceptable":
            return "false_reject"
        if row["reason"]:
            return "unusable"
        return None
    return [{"kind": kind(row), **{key: row[key] for key in (
        "id", "batch", "label", "condition", "candidate", "score", "topRegion", "reason", "box", "predictedBox",
    )}} for row in rows if kind(row)]


def evaluate(model_path: Path, output: Path, cpu: str) -> None:
    catalog, dataset_hash = load_dataset()
    models, spec = load_models(dataset_hash, model_path)
    if spec["sourceSha256"] != source_hashes():
        raise ValueError("Frozen calibration source differs from the evaluation code")
    held = [a for a in catalog.values() if a["split"] == "test"]
    executions = {}
    started_wall, started_cpu = perf_counter(), process_time()
    for version, model in models.items():
        rows = rows_for(held, model.adapter, model.thresholds)
        times = [row["latencyMs"] for row in rows[1:]]
        executions[version] = {
            "thresholds": model.thresholds, "modelSha256": model.artifact_hash,
            "views": tally(rows), "objects": tally(objects(rows)),
            "byBatch": {batch: tally([row for row in rows if row["batch"] == batch]) for batch in ("B07", "B08")},
            "objectsByBatch": {batch: tally(objects([row for row in rows if row["batch"] == batch]))
                               for batch in ("B07", "B08")},
            "byCondition": {condition: tally([row for row in rows if row["condition"] == condition])
                            for condition in ("ordinary", "glare", "pattern")},
            "localization": localization(rows), "examples": examples(rows),
            "latency": {"firstMs": rows[0]["latencyMs"], "p50Ms": float(np.percentile(times, 50)),
                        "p95Ms": float(np.percentile(times, 95)), "warmViewsPerSecond": 1000*len(times)/sum(times),
                        "warmViews": len(times)},
        }
    cpu_core_percent = 100 * (process_time() - started_cpu) / (perf_counter() - started_wall)
    report = {"schemaVersion": 1, "evaluatedAt": datetime.now(UTC).isoformat(),
              "datasetSha256": dataset_hash, "sourceSha256": spec["sourceSha256"], "testBatches": ["B07", "B08"],
              "environment": {"python": platform.python_version(), "opencv": cv.__version__, "numpy": np.__version__,
                              "system": platform.system(), "cpu": cpu, "device": "CPU", "opencvThreads": 1,
                              "processCpuPercentOfOneCore": cpu_core_percent,
                              "peakWorkingSetMiB": peak_working_set_mib()},
              "models": executions}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(json_bytes(report))
    for version, execution in executions.items():
        print(version, execution["views"], execution["latency"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("generate", "baseline", "train", "evaluate"))
    parser.add_argument("--model", type=Path, default=EVIDENCE / "model-v1.json")
    parser.add_argument("--report", type=Path, default=EVIDENCE / "evaluation-v1.json")
    parser.add_argument("--cpu", default=platform.processor())
    args = parser.parse_args()
    cv.setNumThreads(1)
    match args.step:
        case "generate":
            print(generate())
        case "baseline":
            initial()
        case "train":
            train(args.model)
        case "evaluate":
            evaluate(args.model, args.report, args.cpu)


if __name__ == "__main__":
    main()
