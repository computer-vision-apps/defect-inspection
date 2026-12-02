"""The real-product API end to end: categories, uploads, jobs, saved policies and owner isolation.

A small reference-difference model is fitted on a synthetic textured "board", so these tests need no downloads.
"""
import json
import time
from pathlib import Path

import cv2 as cv
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.inspection import policy
from backend.inspection.common import digest, json_bytes
from backend.inspection.detection.artifacts import save_arrays
from backend.inspection.detection.detectors import golden_to_arrays
from backend.inspection.detection.reference import make_golden
from backend.settings import Settings

CATEGORY, MODEL = "demo-board", "reference-orb-v1"
BASE = "http://127.0.0.1:8060"
API = "/api/v1"
GOOD_SCORES = [0.02, 0.03, 0.05, 0.04]
BAD_SCORES = [0.40, 0.50, 0.60]
LOW, HIGH = 0.10, 0.30


def board(seed: int = 11) -> np.ndarray:
    rng = np.random.default_rng(seed)
    image = np.full((480, 640, 3), 120, np.uint8)
    for _ in range(160):
        x, y = int(rng.integers(0, 640)), int(rng.integers(0, 480))
        color = tuple(int(v) for v in rng.integers(20, 235, 3))
        cv.circle(image, (x, y), int(rng.integers(3, 14)), color, -1)
    return image


def moved(image: np.ndarray) -> np.ndarray:
    matrix = cv.getRotationMatrix2D((320, 240), 3, 1.0)
    matrix[:, 2] += (8, -6)
    return cv.warpAffine(image, matrix, (640, 480), borderMode=cv.BORDER_REFLECT)


def scratched(image: np.ndarray) -> np.ndarray:
    damaged = image.copy()
    cv.rectangle(damaged, (300, 200), (380, 250), (0, 0, 0), -1)
    return damaged


def encoded(image: np.ndarray, extension: str = ".png") -> bytes:
    ok, data = cv.imencode(extension, image)
    assert ok
    return bytes(data)


def build_dataset(data_root: Path) -> str:
    """A prepared dataset with one good and one damaged test photo and one training photo. Returns its hash."""
    folder = data_root / "prepared" / "visa" / "board"
    (folder / "images").mkdir(parents=True)
    items = []
    for name, split, label, image in (("t0", "test", "good", moved(board())),
                                      ("t1", "test", "defect", scratched(moved(board()))),
                                      ("n0", "train", "good", board())):
        raw = encoded(image)
        (folder / "images" / f"{name}.png").write_bytes(raw)
        items.append({"id": name, "split": split, "label": label, "defectTypes": [] if label == "good" else ["hole"],
                      "primaryDefect": None if label == "good" else "hole", "image": f"images/{name}.png",
                      "mask": None, "sha256": digest(raw), "width": 640, "height": 480})
    manifest = json_bytes({"schemaVersion": 1, "dataset": "visa", "category": "board", "license": "CC BY 4.0",
                           "items": items})
    (folder / "manifest.json").write_bytes(manifest)
    return digest(manifest)


def build_artifacts(root: Path, data_hash: str) -> Path:
    folder = root / CATEGORY
    model_hash = save_arrays(folder / "ref.npz", golden_to_arrays(make_golden(board())), {})
    zero = "0" * 64
    manifest = {
        "schemaVersion": 1, "category": CATEGORY, "dataset": "visa", "datasetCategory": "board",
        "license": "CC BY 4.0", "dataManifestSha256": data_hash, "trainImages": 1,
        "backbone": {"file": "none.onnx", "sha256": zero},
        "models": {MODEL: {"family": "reference", "file": "ref.npz", "sha256": model_hash, "config": {}}},
    }
    scores = {f"good-{i}": s for i, s in enumerate(GOOD_SCORES)} | {f"bad-{i}": s for i, s in enumerate(BAD_SCORES)}
    images = {name: {"label": "good" if name.startswith("good") else "defect",
                     "defectType": None if name.startswith("good") else "hole"} for name in scores}
    flags = [images[name]["label"] == "defect" for name in scores]
    counts = policy.count(list(scores.values()), flags, LOW, HIGH).as_dict()
    validation = {"schemaVersion": 1, "category": CATEGORY, "split": "val", "dataManifestSha256": data_hash,
                  "images": images, "models": {MODEL: {"scores": scores, "default": {
                      "low": LOW, "high": HIGH, "costs": [6, 3, 1], "counts": counts}}}}
    (folder / "manifest.json").write_bytes(json_bytes(manifest))
    (folder / "validation.json").write_bytes(json_bytes(validation))
    return root


@pytest.fixture
def make_client(tmp_path: Path):
    stack: list[TestClient] = []

    def build(**overrides) -> TestClient:
        data_hash = build_dataset(tmp_path / "data")
        settings = Settings(artifacts_dir=build_artifacts(tmp_path / "artifacts", data_hash),
                            data_root=tmp_path / "data", **overrides)
        client = TestClient(create_app(tmp_path / "db.sqlite3", settings=settings), base_url=BASE)
        client.__enter__()
        stack.append(client)
        assert client.post(API + "/session").status_code == 204
        return client

    yield build
    for client in stack:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


def upload(client: TestClient, image: np.ndarray, name: str = "photo.png") -> str:
    response = client.post(API + "/uploads", content=encoded(image), headers={
        "Content-Type": "image/png", "X-File-Name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def run(client: TestClient, uploads: list[str], key: str, **extra) -> dict:
    body = {"category": CATEGORY, "assetIds": uploads, "modelVersion": MODEL, "requestKey": key, **extra}
    response = client.post(API + "/inspections", json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        job = client.get(f"{API}/inspections/{job_id}").json()
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.1)
    raise AssertionError("The job did not finish")


def test_categories_list_the_fitted_models_with_their_default_policy(client):
    listing = {item["id"]: item for item in client.get(API + "/categories").json()}
    assert {CATEGORY, "synthetic-tray"} <= set(listing)
    item = listing[CATEGORY]
    assert (item["dataset"], item["license"]) == ("visa", "CC BY 4.0")
    model = item["models"][0]
    assert (model["version"], model["family"]) == (MODEL, "reference")
    assert (model["defaultPolicy"]["low"], model["defaultPolicy"]["high"]) == (LOW, HIGH)
    assert model["defaultPolicy"]["counts"]["defective"] == len(BAD_SCORES)


def test_an_uploaded_photo_is_scored_and_shown_with_a_heat_map(client):
    golden = board()
    ids = [upload(client, moved(golden), "good.png"), upload(client, scratched(moved(golden)), "bad.png"),
           upload(client, np.full((480, 640, 3), 128, np.uint8), "grey.png")]
    job = run(client, ids, "request-key-real-0001")
    assert job["status"] == "completed" and job["category"] == CATEGORY
    good, bad, grey = (next(f for f in job["findings"] if f["assetId"] == i) for i in ids)
    assert good["candidate"] == "PASS_CANDIDATE" and good["score"] < LOW
    assert bad["candidate"] == "DEFECT_CANDIDATE" and bad["score"] >= HIGH
    x, y, w, h = bad["box"]
    assert x < 380 and x + w > 300 and y < 250 and y + h > 200
    assert good["alignment"]["status"] == "ok"
    assert grey["candidate"] == "REVIEW_REQUIRED" and grey["score"] is None
    assert grey["reason"] == "alignment_failed" and grey["alignment"]["status"] == "failed"
    picture = client.get(f"{API}/inspections/{job['id']}/findings/{ids[1]}/overlay")
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/png"
    assert picture.content.startswith(b"\x89PNG")


def test_one_browser_cannot_use_or_read_another_browsers_upload(client, make_client):
    photo = upload(client, board())
    stranger = TestClient(client.app, base_url=BASE)
    assert stranger.post(API + "/session").status_code == 204
    assert stranger.get(f"{API}/uploads/{photo}/photo").status_code == 404
    assert stranger.get(API + "/uploads").json() == []
    body = {"category": CATEGORY, "assetIds": [photo], "modelVersion": MODEL, "requestKey": "request-key-real-0002"}
    refused = stranger.post(API + "/inspections", json=body)
    assert (refused.status_code, refused.json()["code"]) == (404, "upload_not_found")
    assert client.delete(f"{API}/uploads/{photo}").status_code == 204
    assert client.get(API + "/uploads").json() == []


def test_uploads_must_be_images_within_the_byte_limit(make_client):
    small = make_client(max_upload_bytes=20_000)
    headers = {"Content-Type": "image/png", "X-File-Name": "x.png"}
    refused = small.post(API + "/uploads", content=b"not an image at all" * 20, headers=headers)
    assert (refused.status_code, refused.json()["code"]) == (415, "unsupported_image")
    noisy = np.random.default_rng(3).integers(0, 255, (300, 300, 3), dtype=np.uint8)
    big = small.post(API + "/uploads", content=encoded(noisy), headers=headers)
    assert (big.status_code, big.json()["code"]) == (413, "body_too_large")
    wrong = small.post(API + "/uploads", content=encoded(board()), headers={**headers, "Content-Type": "text/plain"})
    assert (wrong.status_code, wrong.json()["code"]) == (415, "image_required")
    assert small.get(API + "/uploads").json() == []


def test_policies_are_versioned_and_never_overwritten(client):
    path = f"{API}/categories/{CATEGORY}/models/{MODEL}/policies"
    first = client.get(path).json()
    assert [(p["version"], p["low"], p["high"]) for p in first] == [(1, LOW, HIGH)]
    saved = client.post(path, json={"expectedVersion": 1, "low": 0.045, "high": 0.2, "note": "stricter"})
    assert saved.status_code == 201
    second = saved.json()[-1]
    assert second["version"] == 2
    # Counts are computed by the server from the validation scores, not taken from the browser.
    assert (second["counts"]["falseRejects"], second["counts"]["falseAccepts"], second["counts"]["reviewRequired"]) \
        == (0, 0, 1)  # only the 0.05 score lands in [0.045, 0.2)
    stale = client.post(path, json={"expectedVersion": 1, "low": 0.05, "high": 0.2, "note": "again"})
    assert (stale.status_code, stale.json()["code"]) == (409, "policy_version_changed")
    backwards = client.post(path, json={"expectedVersion": 2, "low": 0.5, "high": 0.2, "note": "bad"})
    assert backwards.status_code == 422
    assert [p["version"] for p in client.get(path).json()] == [1, 2]
    stranger = TestClient(client.app, base_url=BASE)
    stranger.post(API + "/session")
    assert [p["version"] for p in stranger.get(path).json()] == [1]


def test_a_job_keeps_the_thresholds_of_the_policy_it_was_started_with(client):
    path = f"{API}/categories/{CATEGORY}/models/{MODEL}/policies"
    client.post(path, json={"expectedVersion": 1, "low": 0.0005, "high": 0.0006, "note": "extreme"})
    photo = upload(client, moved(board()))
    job = run(client, [photo], "request-key-real-0003", policyVersion=2)
    assert job["policy"]["version"] == 2
    finding = job["findings"][0]
    assert (finding["low"], finding["high"]) == (0.0005, 0.0006) and finding["candidate"] == "DEFECT_CANDIDATE"
    default = run(client, [photo], "request-key-real-0004")
    assert default["policy"]["version"] == 1 and default["findings"][0]["candidate"] == "PASS_CANDIDATE"
    missing = client.post(API + "/inspections", json={
        "category": CATEGORY, "assetIds": [photo], "modelVersion": MODEL, "requestKey": "request-key-real-0005",
        "policyVersion": 9})
    assert (missing.status_code, missing.json()["code"]) == (404, "policy_not_found")


def test_validation_scores_feed_the_threshold_explorer(client):
    data = client.get(f"{API}/categories/{CATEGORY}/models/{MODEL}/validation").json()
    assert len(data["images"]) == len(GOOD_SCORES) + len(BAD_SCORES)
    assert sum(item["label"] == "defect" for item in data["images"]) == len(BAD_SCORES)
    assert {item["score"] for item in data["images"]} == set(GOOD_SCORES + BAD_SCORES)


def test_requests_for_unknown_categories_models_and_mismatched_assets_are_refused(client):
    photo = upload(client, board())
    body = {"category": CATEGORY, "assetIds": [photo], "modelVersion": MODEL, "requestKey": "request-key-real-0006"}
    unknown = client.post(API + "/inspections", json={**body, "category": "no-such-thing"})
    assert (unknown.status_code, unknown.json()["code"]) == (404, "category_not_found")
    model = client.post(API + "/inspections", json={**body, "modelVersion": "padim-r18-v9"})
    assert (model.status_code, model.json()["code"]) == (404, "model_not_found")
    tray = client.post(API + "/inspections", json={**body, "category": "synthetic-tray"})
    assert tray.status_code in (404, 422)
    assert json.loads(client.get(API + "/categories").content)  # still serving


def test_dataset_samples_can_be_listed_shown_and_inspected(client):
    listing = client.get(f"{API}/categories/{CATEGORY}/samples").json()
    assert [(s["id"], s["label"], s["defectType"]) for s in listing] == [
        ("s-t0", "good", None), ("s-t1", "defect", "hole")]
    assert next(c for c in client.get(API + "/categories").json() if c["id"] == CATEGORY)["samples"] == 2
    shown = client.get(f"{API}/categories/{CATEGORY}/samples/s-t1/photo")
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/png"
    job = run(client, ["s-t0", "s-t1"], "request-key-real-0007")
    by_asset = {f["assetId"]: f for f in job["findings"]}
    assert by_asset["s-t0"]["candidate"] == "PASS_CANDIDATE"
    assert by_asset["s-t1"]["candidate"] == "DEFECT_CANDIDATE"


def test_only_test_split_samples_are_available(client):
    body = {"category": CATEGORY, "assetIds": ["s-n0"], "modelVersion": MODEL, "requestKey": "request-key-real-0008"}
    refused = client.post(API + "/inspections", json=body)
    assert (refused.status_code, refused.json()["code"]) == (404, "sample_not_found")
    assert client.get(f"{API}/categories/{CATEGORY}/samples/s-n0/photo").status_code == 404
