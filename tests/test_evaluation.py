import json

import cv2 as cv
import numpy as np
import pytest

from backend.inspection import ranking
from backend.inspection.common import ROOT, digest
from backend.inspection.detection import Alignment, Inference
from backend.inspection.detection.reference import ReferenceDetector, make_golden
from backend.inspection.prepared import PreparedSet, Sample
from tools import record_playback
from tools.demo_category import board
from tools.evaluate import evaluate_model
from tools.results_table import load_reports, render, replace_block
from tools.scoring import STANDARD, Scored, score_samples, standard_pair


def sample(name: str, label: str) -> Sample:
    return Sample(name, "test", label, (), None, "", None, "", 2, 2)


def test_abstentions_stay_in_review_and_missing_masks_stay_out_of_pixel_auroc():
    normal, found, missing = sample("normal", "good"), sample("found", "defect"), sample("missing", "defect")
    blank = np.zeros((2, 2), dtype=bool)
    truth = np.eye(2, dtype=bool)
    rows = [Scored(normal, 0.0, None, None, 1, blank, blank),
            Scored(found, 1.0, None, None, 1, truth, truth),
            Scored(missing, None, "unavailable", None, 1, None, None)]
    result = evaluate_model(rows, {"low": 0.25, "high": 0.75})
    assert result["imageAuroc"] == result["pixelAuroc"] == 1.0
    assert result["scoreCoverage"] == {"defective": 1, "good": 1, "pixelMasks": 1, "pixelGood": 1}
    assert result["unscored"] == result["operatingPoint"]["reviewRequired"] == 1
    assert result["operatingPoint"]["total"] == 3
    abstained = evaluate_model(rows[-1:], {"low": 0.25, "high": 0.75})
    assert abstained["imageAuroc"] is abstained["pixelAuroc"] is None


def test_only_good_photos_can_use_a_blank_mask(monkeypatch: pytest.MonkeyPatch):
    dataset = PreparedSet.__new__(PreparedSet)
    heat = np.ones((2, 2), dtype=np.float32)
    inference = Inference(1.0, heat, np.zeros((2, 2, 3), dtype=np.uint8))
    monkeypatch.setattr(dataset, "read_mask", lambda _: None)
    assert standard_pair(dataset, sample("defective", "defect"), inference) == (None, None)
    assert standard_pair(dataset, sample("normal", "good"), Inference(None, None, inference.base)) == (None, None)
    mapped, blank = standard_pair(dataset, sample("normal", "good"), inference)
    assert mapped.shape == blank.shape == (STANDARD, STANDARD)
    assert mapped.all() and not blank.any()
    monkeypatch.setattr(dataset, "read_mask", lambda _: np.eye(2, dtype=np.uint8))
    _, truth = standard_pair(dataset, sample("defective", "defect"), inference)
    assert truth.any() and not truth.all()


def test_pixel_ranking_compares_reference_map_and_mask_in_the_same_coordinates(monkeypatch):
    golden = board()
    dx = 96
    transform = np.array([[1, 0, dx], [0, 1, 0], [0, 0, 1]], dtype=np.float64)
    photo = cv.warpPerspective(golden, np.linalg.inv(transform), (640, 480), borderMode=cv.BORDER_REFLECT)
    truth = np.zeros((480, 640), np.uint8)
    truth[200:240, 110:150] = 1
    photo[truth > 0] = 0
    dataset = PreparedSet.__new__(PreparedSet)
    monkeypatch.setattr(dataset, "read_image", lambda _: photo)
    monkeypatch.setattr(dataset, "read_mask", lambda _: truth)
    monkeypatch.setattr("backend.inspection.detection.reference.estimate_homography",
                        lambda *_: (transform, Alignment("ok", 30, 30, 1.0)))
    detector = ReferenceDetector(make_golden(golden))
    row, = score_samples(detector, dataset, [sample("moved", "defect")], keep_maps=True)
    assert ranking.auroc(row.standard_map, row.standard_mask) > 0.98
    assert row.standard_map.size < STANDARD * STANDARD  # only the compared overlap contributes
    truth[:] = 0
    truth[200:240, -30:] = 1
    inference = detector.infer(photo)
    assert standard_pair(dataset, sample("cropped", "defect"), inference) == (None, None)


def test_readme_rows_and_score_counts_match_the_frozen_reports():
    reports = load_reports()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert replace_block(readme, render(reports)) == readme
    assert sum(len(report["models"]) for report in reports) == 16
    assert {report["category"] for report in reports if report["skippedModels"]} == {"mvtec-carpet", "mvtec-metal_nut"}
    for report in reports:
        frozen = json.loads((ROOT / "evidence" / "data" / f"{report['category']}.json").read_bytes())
        assert report["dataManifestSha256"] == frozen["manifestSha256"]
        for model in report["models"].values():
            assert [row["id"] for row in model["images"]] == sorted(frozen["testIds"])
            scored = [row for row in model["images"] if row["score"] is not None]
            coverage = model["scoreCoverage"]
            counts = model["operatingPoint"]
            assert coverage["defective"] == sum(row["label"] == "defect" for row in scored)
            assert coverage["good"] == len(scored) - coverage["defective"]
            assert coverage["pixelMasks"] <= counts["defective"] and coverage["pixelGood"] <= counts["good"]
            assert report["testImages"] - len(scored) == model["unscored"] <= counts["reviewRequired"]


def test_playback_uses_the_frozen_pcb1_scores_and_only_its_verified_media():
    recorded = json.loads((ROOT / "web" / "pcb1-playback.json").read_bytes())
    report = json.loads((ROOT / "evidence" / "real" / "visa-pcb1.json").read_bytes())
    model = report["models"][recorded["model"]]
    assert recorded["category"] == "visa-pcb1"
    assert recorded["modelSha256"] == model["artifactSha256"]
    assert recorded["dataManifestSha256"] == report["dataManifestSha256"]
    assert (recorded["low"], recorded["high"]) == (model["policy"]["low"], model["policy"]["high"])
    frozen = {row["id"]: row for row in model["images"]}
    assert [(case["kind"], case["id"]) for case in recorded["cases"]] == [
        (kind, row["id"]) for kind, row in record_playback.examples(model["images"])
    ]
    assert {(case["label"], case["candidate"]) for case in recorded["cases"]} == {
        ("defect", "DEFECT_CANDIDATE"), ("defect", "PASS_CANDIDATE"), ("good", "DEFECT_CANDIDATE"),
    }
    media = ROOT / "public" / "playback"
    expected_files = set()
    for case in recorded["cases"]:
        row = frozen[case["id"]]
        assert all(case[key] == row[key] for key in ("score", "label", "candidate"))
        for name, sha in case["mediaSha256"].items():
            file = media / f"{case['id']}-{name}.webp"
            data = file.read_bytes()
            assert digest(data) == sha
            assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
            offset = 12
            while offset + 8 <= len(data):
                kind, size = data[offset:offset + 4], int.from_bytes(data[offset + 4:offset + 8], "little")
                assert kind not in {b"EXIF", b"XMP "}
                offset += 8 + size + (size % 2)
            assert offset == len(data)
            expected_files.add(file)
    assert set(media.iterdir()) == expected_files


@pytest.mark.realdata
def test_playback_recording_reproduces_when_checked_inputs_are_available(tmp_path, monkeypatch):
    if not (ROOT / record_playback.DATA_ROOT / "prepared/visa/pcb1/manifest.json").is_file() or not (
        record_playback.ARTIFACTS / "visa-pcb1/padim-r18-v1.npz"
    ).is_file():
        pytest.skip("Requires the registered VisA PCB1 data and PaDiM artifact")
    saved = json.loads(record_playback.RECORD.read_bytes())
    monkeypatch.setattr(record_playback, "RECORD", tmp_path / "recording.json")
    monkeypatch.setattr(record_playback, "MEDIA", tmp_path / "media")
    record_playback.main()
    reproduced = json.loads(record_playback.RECORD.read_bytes())
    for expected, found in zip(saved["cases"], reproduced["cases"], strict=True):
        assert (expected["id"], expected["score"], expected["candidate"]) == (
            found["id"], found["score"], found["candidate"],
        )
        for name, sha in found["mediaSha256"].items():
            assert digest((record_playback.MEDIA / f"{found['id']}-{name}.webp").read_bytes()) == sha
