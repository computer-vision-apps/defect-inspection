"""Record three VisA PCB1 cases from the frozen PaDiM run, using existing data and artifacts."""
import json
import math

import cv2 as cv
import numpy as np

from backend.inspection.categories import ARTIFACTS, Artifacts
from backend.inspection.common import ROOT, digest, json_bytes
from backend.inspection.detection.maps import overlay, top_box
from backend.inspection.prepared import PreparedSet
from backend.inspection.vision import DEFECT, PASS, classify
from tools.data.prepare import SPLIT_DIR
from tools.data.sources import DATA_ROOT
from tools.evaluate import REPORTS

CATEGORY = "visa-pcb1"
VERSION = "padim-r18-v1"
MEDIA = ROOT / "public" / "playback"
RECORD = ROOT / "web" / "pcb1-playback.json"


def examples(rows: list[dict]) -> list[tuple[str, dict]]:
    def matching(label: str, candidate: str) -> list[dict]:
        return sorted((row for row in rows if row["label"] == label and row["candidate"] == candidate),
                      key=lambda row: (row["score"], row["id"]))

    correct = matching("defect", DEFECT)
    misses = matching("defect", PASS)
    alarms = matching("good", DEFECT)
    return [("flaggedDefect", correct[-1]), ("missedDefect", misses[len(misses) // 2]),
            ("falseAlarm", alarms[len(alarms) // 2])]


def media_bytes(image: np.ndarray) -> bytes:
    ok, encoded = cv.imencode(".webp", image, [cv.IMWRITE_WEBP_QUALITY, 90])
    if not ok:
        raise ValueError("Could not encode the playback image")
    return encoded.tobytes()


def main() -> None:
    data = PreparedSet(ROOT / DATA_ROOT / "prepared" / "visa" / "pcb1")
    frozen = json.loads((SPLIT_DIR / f"{CATEGORY}.json").read_bytes())
    report = json.loads((REPORTS / f"{CATEGORY}.json").read_bytes())
    model = report["models"][VERSION]
    library = Artifacts(ARTIFACTS, threads=2)
    entry = library.categories[CATEGORY].models[VERSION]
    if (data.manifest_sha256 != frozen["manifestSha256"] or data.manifest_sha256 != report["dataManifestSha256"]
            or entry.sha256 != model["artifactSha256"] or data.license != "CC BY 4.0"):
        raise ValueError("Playback requires the registered VisA split and evaluated model")
    detector = library.detector(CATEGORY, VERSION)
    rule = model["policy"]
    low, high = rule["low"], rule["high"]
    cases = []
    pictures = {}
    for kind, row in examples(model["images"]):
        sample = data.samples[row["id"]]
        if sample.id not in frozen["testIds"] or sample.split != "test" or sample.label != row["label"]:
            raise ValueError(f"{sample.id} differs from the frozen test record")
        result = detector.infer(data.read_image(sample))
        if (result.anomaly_map is None or result.score is None
                or not math.isclose(result.score, row["score"], abs_tol=1e-4)
                or classify(result.score, low, high) != row["candidate"]):
            raise ValueError(f"{sample.id} did not reproduce the saved score and candidate")
        heat = overlay(result.base, result.anomaly_map, low, high, top_box(result.anomaly_map))
        pair = {"photo": media_bytes(result.base), "heat": media_bytes(heat)}
        pictures.update({f"{sample.id}-{name}.webp": content for name, content in pair.items()})
        cases.append({"kind": kind, "id": sample.id, "score": row["score"], "candidate": row["candidate"],
                      "label": sample.label, "sourceImageSha256": sample.sha256,
                      "mediaSha256": {name: digest(content) for name, content in pair.items()}})
    record = {"category": CATEGORY, "model": VERSION, "modelSha256": entry.sha256,
              "dataManifestSha256": data.manifest_sha256, "low": low, "high": high, "cases": cases}
    MEDIA.mkdir(parents=True, exist_ok=True)
    for name, content in pictures.items():
        (MEDIA / name).write_bytes(content)
    RECORD.write_bytes(json_bytes(record))


if __name__ == "__main__":
    main()
