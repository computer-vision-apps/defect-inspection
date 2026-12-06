"""Choose each model's default thresholds on the validation split. The test split is never opened here.

    python -m tools.calibrate visa pcb1

Writes `artifacts/<category>/validation.json`: the validation scores (used by the app's threshold explorer)
and the default policy of every model.
"""
import argparse
from pathlib import Path

from backend.inspection import policy
from backend.inspection.categories import ARTIFACTS, Artifacts
from backend.inspection.common import ROOT, json_bytes
from backend.inspection.prepared import PreparedSet
from tools.data.sources import DATA_ROOT
from tools.scoring import score_samples


def default_policy(scores: list[float | None], is_defect: list[bool]) -> dict | None:
    """The default thresholds and what they would have done on these validation scores.

    Returns None when no photo has a score (for example a reference model that cannot align any photo of a
    symmetric part): there is nothing to choose thresholds from, and the app does not offer that model.
    """
    usable = [(score, defect) for score, defect in zip(scores, is_defect, strict=True) if score is not None]
    if not usable:
        return None
    low, high = policy.choose([score for score, _ in usable], [defect for _, defect in usable])
    counts = policy.count(scores, is_defect, low, high)
    return {"low": low, "high": high, "costs": list(policy.DEFAULT_COSTS), "counts": counts.as_dict()}


def calibrate(dataset: str, category: str, data_root: Path, artifacts: Path) -> dict:
    data = PreparedSet(data_root / "prepared" / dataset / category)
    library = Artifacts(artifacts)
    record = library.categories[f"{dataset}-{category}"]
    if record.data_manifest_sha256 != data.manifest_sha256:
        raise SystemExit("The models were fitted on different data than the prepared files; fit again")
    validation = data.split("val")
    images = {s.id: {"label": s.label, "defectType": s.primary_defect} for s in validation}
    flags = [s.is_defect for s in validation]
    models = {}
    for version in record.models:
        scored = score_samples(library.detector(record.id, version), data, validation)
        values = {item.sample.id: item.score for item in scored}
        chosen = default_policy([item.score for item in scored], flags)
        models[version] = {"scores": values, "default": chosen}
        if chosen is None:
            print(f"{record.id} {version}: no validation photo could be scored, so no policy was chosen")
            continue
        counts = chosen["counts"]
        print(f"{record.id} {version}: low {chosen['low']:.4f} high {chosen['high']:.4f}  "
              f"FA {counts['falseAccepts']}/{counts['defective']} FR {counts['falseRejects']}/{counts['good']} "
              f"review {counts['reviewRequired']}/{counts['total']} (validation)")
    result = {"schemaVersion": 1, "category": record.id, "split": "val",
              "dataManifestSha256": data.manifest_sha256, "images": images, "models": models}
    (record.directory / "validation.json").write_bytes(json_bytes(result))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", choices=("visa", "mvtec"))
    parser.add_argument("category")
    parser.add_argument("--data-root", type=Path, default=ROOT / DATA_ROOT)
    parser.add_argument("--artifacts", type=Path, default=ARTIFACTS)
    args = parser.parse_args()
    calibrate(args.dataset, args.category, args.data_root, args.artifacts)


if __name__ == "__main__":
    main()
