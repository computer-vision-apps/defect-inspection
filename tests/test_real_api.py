"""The real-product API end to end: categories, uploads, jobs, saved policies and owner isolation.

A small reference-difference model is fitted on a synthetic textured "board" (see `tools.demo_category`), so these
tests need no downloads.
"""
import json
import shutil
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend import app as backend_app
from backend.app import create_app
from backend.inspection.common import ROOT
from backend.settings import Settings
from tools.demo_category import (
    BAD_SCORES,
    CATEGORY,
    GOOD_SCORES,
    HIGH,
    LOW,
    MODEL,
    board,
    build_artifacts,
    build_dataset,
    encoded,
    moved,
    scratched,
)

BASE = "http://127.0.0.1:8060"
API = "/api/v1"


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


@pytest.mark.parametrize("broken", ["missing_model", "model_bytes", "manifest", "validation"])
def test_unusable_artifacts_leave_the_tray_and_recorded_sample_available(tmp_path, monkeypatch, broken):
    # The app serves recorded samples from the built workspace. Seed a temporary one from the tracked sources so
    # the test needs no prior `npm run build`.
    dist = tmp_path / "dist"
    shutil.copytree(ROOT / "public" / "playback", dist / "playback")
    monkeypatch.setattr(backend_app, "DIST", dist)
    data = tmp_path / "data"
    found = build_artifacts(tmp_path / "artifacts", build_dataset(data))
    folder = found / CATEGORY
    manifest = folder / "manifest.json"
    model = folder / json.loads(manifest.read_bytes())["models"][MODEL]["file"]
    if broken == "missing_model":
        model.unlink()
    else:
        path = {"model_bytes": model, "manifest": manifest, "validation": folder / "validation.json"}[broken]
        path.write_bytes(b"corrupt")
    settings = Settings(artifacts_dir=found, data_root=data)
    with TestClient(create_app(tmp_path / "receipts.sqlite3", settings=settings), base_url=BASE) as browser:
        assert browser.get("/health/ready").status_code == 200
        assert browser.post(API + "/session").status_code == 204
        listing = browser.get(API + "/categories")
        assert listing.status_code == 200
        assert [item["id"] for item in listing.json()] == ["synthetic-tray"]
        assert browser.get("/playback/pcb1-a093-photo.webp").status_code == 200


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
    assert job["policy"] == {"version": 2, "low": 0.0005, "high": 0.0006}
    finding = job["findings"][0]
    assert (finding["low"], finding["high"]) == (0.0005, 0.0006) and finding["candidate"] == "DEFECT_CANDIDATE"
    newer = client.post(path, json={"expectedVersion": 2, "low": 0.8, "high": 0.9, "note": "version 3"})
    assert newer.status_code == 201 and newer.json()[-1]["version"] == 3
    stored = client.get(f"{API}/inspections/{job['id']}").json()
    assert stored["policy"] == job["policy"]
    assert stored["findings"][0] == finding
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


def test_config_tells_the_browser_the_limits_it_must_respect(make_client):
    config = make_client(max_upload_bytes=5_000_000, items_per_job=7).get(API + "/config").json()
    assert config == {"mode": "local", "maxUploadBytes": 5_000_000, "itemsPerJob": 7, "ttlMinutes": None}


def test_a_url_encoded_file_name_is_decoded_and_made_safe(client):
    response = client.post(API + "/uploads", content=encoded(board()), headers={
        "Content-Type": "image/png", "X-File-Name": "caf%C3%A9%20..%2F..%2Fboard%3F.png"})
    assert response.status_code == 201
    assert response.json()["name"] == "board_.png"  # the folder part is dropped, the "?" is replaced


def test_the_health_endpoints_name_the_app_plainly(client):
    assert client.get("/health/live").json() == {"project": "quality-bench", "status": "ok"}
    ready = client.get("/health/ready").json()
    assert ready["project"] == "quality-bench" and ready["status"] == "ready"
