"""The public demo: allowed hosts, short retention, admission limits before any decoding, and licence-aware samples."""
import time

import pytest
from fastapi.testclient import TestClient

from backend.inspection.admission import Concurrency, RateLimiter
from backend.inspection.categories import Artifacts
from backend.inspection.real import Samples
from backend.serve import resolve_bind
from tools.demo_category import CATEGORY, MODEL, board, build_artifacts, build_dataset, encoded

HOST = "bench.example.org"
PUBLIC = f"https://{HOST}"
API = "/api/v1"
DEMO = {"mode": "demo", "allowed_hosts": (HOST,), "ttl_minutes": 30, "requests_per_minute": 3, "max_active_jobs": 2,
        "items_per_job": 6, "job_seconds": 20.0, "onnx_threads": 1}


def send(client: TestClient, forwarded: str | None = None):
    headers = {"Content-Type": "image/png"}
    if forwarded:
        headers["X-Forwarded-For"] = forwarded
    return client.post(API + "/uploads", content=encoded(board()), headers=headers)


def test_the_demo_answers_only_to_its_own_host_names_and_the_local_health_check(make_client):
    client = make_client(PUBLIC, **DEMO)
    assert client.get(API + "/categories").status_code == 200
    refused = client.get(API + "/categories", headers={"Host": "evil.example.net"})
    assert (refused.status_code, refused.json()["code"]) == (403, "local_origin_required")
    cross = client.post(API + "/uploads", content=b"x", headers={"Content-Type": "image/png",
                                                                  "Origin": "https://evil.example.net"})
    assert cross.status_code == 403
    assert client.get("/health/live", headers={"Host": "127.0.0.1:8060"}).status_code == 200


def test_the_demo_session_cookie_is_secure_and_expires_with_the_demo_retention(make_client):
    client = make_client(PUBLIC, **DEMO)
    fresh = TestClient(client.app, base_url=PUBLIC).post(API + "/session")
    cookie = fresh.headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "Max-Age=1800" in cookie
    assert "max-age=31536000" in client.get(API + "/config").headers["strict-transport-security"]
    local = make_client(**{})  # the default local app has neither
    assert "strict-transport-security" not in local.get(API + "/config").headers
    plain = TestClient(local.app, base_url="http://127.0.0.1:8060").post(API + "/session")
    assert "Secure" not in plain.headers["set-cookie"]


def test_uploads_beyond_the_rate_limit_get_429_before_the_body_is_decoded(make_client):
    client = make_client(PUBLIC, **DEMO)
    assert [send(client, forwarded=f"9.9.9.{n}").status_code for n in range(3)] == [201, 201, 201]
    blocked = send(client, forwarded="9.9.9.99")  # a changed X-Forwarded-For does not buy a new budget
    assert (blocked.status_code, blocked.json()["code"]) == (429, "rate_limited")
    assert int(blocked.headers["retry-after"]) >= 1 and blocked.headers["cache-control"] == "no-store"
    assert len(client.get(API + "/uploads").json()) == 3  # the refused photo was never stored
    assert client.get(API + "/categories").status_code == 200  # reading is not limited


def test_forwarded_addresses_count_only_when_they_come_from_a_configured_proxy(make_client):
    client = make_client(PUBLIC, **{**DEMO, "requests_per_minute": 1, "trusted_proxies": ("testclient",)})
    assert send(client, forwarded="1.1.1.1").status_code == 201
    assert send(client, forwarded="2.2.2.2").status_code == 201  # another visitor behind the proxy
    assert send(client, forwarded="1.1.1.1").status_code == 429


def test_sample_photos_of_non_commercial_data_are_refused_even_if_a_category_slipped_through(tmp_path):
    licence = "CC BY-NC-SA 4.0"
    root = build_artifacts(tmp_path / "artifacts", build_dataset(tmp_path / "data", licence), licence)
    library = Artifacts(root)  # a library that does allow such categories
    record = library.categories[CATEGORY]
    assert len(Samples(tmp_path / "data", library).listing(record)) == 2
    assert Samples(tmp_path / "data", library, allow_non_commercial=False).listing(record) == []


def test_the_same_samples_are_shown_on_your_own_computer(make_client):
    local = make_client(license_text="CC BY-NC-SA 4.0")
    assert len(local.get(f"{API}/categories/{CATEGORY}/samples").json()) == 2


def test_expired_work_is_deleted_with_everything_that_hangs_off_it(make_client):
    client = make_client(PUBLIC, **{**DEMO, "requests_per_minute": 60})
    photo = send(client).json()["id"]
    job = client.post(API + "/inspections", json={"category": CATEGORY, "assetIds": [photo], "modelVersion": MODEL,
                                                  "requestKey": "request-key-demo-0001"}).json()["id"]
    deadline = time.monotonic() + 30
    while client.get(f"{API}/inspections/{job}").json()["status"] != "completed" and time.monotonic() < deadline:
        time.sleep(0.1)
    review = {"assetId": photo, "expectedVersion": 0, "disposition": "accept", "reason": "Looks fine"}
    assert client.patch(f"{API}/inspections/{job}/review", json=review).status_code == 200
    store = client.app.state.store
    assert store.purge_before("1970-01-01T00:00:00.000+00:00") == 0  # nothing is older than the cutoff
    assert store.purge_before("2999-01-01T00:00:00.000+00:00") > 0
    with store.connection() as db:
        counts = [db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                  for table in ("jobs", "findings", "review_events", "uploads")]
    assert counts == [0, 0, 0, 0]
    assert client.get(f"{API}/inspections/{job}").status_code == 404


def test_active_jobs_survive_the_purge_so_a_running_batch_is_not_pulled_away(make_client):
    client = make_client(PUBLIC, **{**DEMO, "requests_per_minute": 60})
    store = client.app.state.store
    photo = send(client).json()["id"]
    client.app.state.worker.stop.set()  # keep the job queued
    client.app.state.worker.wake.set()
    client.app.state.worker.thread.join()
    job = client.post(API + "/inspections", json={"category": CATEGORY, "assetIds": [photo], "modelVersion": MODEL,
                                                  "requestKey": "request-key-demo-0002"}).json()["id"]
    store.purge_before("2999-01-01T00:00:00.000+00:00")
    assert client.get(f"{API}/inspections/{job}").status_code == 200


def test_the_rate_limiter_forgets_old_requests_and_refuses_new_clients_when_full():
    clock = [0.0]
    limiter = RateLimiter(per_minute=2, max_clients=2, now=lambda: clock[0])
    assert [limiter.allow("a"), limiter.allow("a"), limiter.allow("a")] == [True, True, False]
    assert limiter.retry_after("a") >= 1
    assert limiter.allow("b")
    assert not limiter.allow("c")  # the table is full of live clients: fail closed instead of evicting them
    clock[0] = 61.0
    assert limiter.allow("a") and limiter.allow("c")  # expired entries made room


def test_concurrency_slots_are_released_even_when_the_work_fails():
    gate = Concurrency(1)
    with pytest.raises(RuntimeError), gate.slot() as first:
        assert first
        with gate.slot() as second:
            assert not second
        raise RuntimeError("the request failed")
    with gate.slot() as again:
        assert again


def test_a_non_loopback_address_is_only_allowed_in_the_demo_mode():
    assert resolve_bind({}) == ("127.0.0.1", 8060)
    assert resolve_bind({"DEFECT_PORT": "9000"}) == ("127.0.0.1", 9000)
    with pytest.raises(SystemExit, match="DEFECT_MODE=demo"):
        resolve_bind({"DEFECT_HOST": "0.0.0.0"})
    assert resolve_bind({"DEFECT_MODE": "demo", "DEFECT_ALLOWED_HOSTS": HOST, "DEFECT_HOST": "0.0.0.0"})[0] == "0.0.0.0"
    with pytest.raises(SystemExit, match="DEFECT_PORT"):
        resolve_bind({"DEFECT_PORT": "99999"})


def test_the_public_demo_does_not_serve_models_fitted_on_non_commercial_data(make_client):
    public = make_client(PUBLIC, license_text="CC BY-NC-SA 4.0", **DEMO)
    assert CATEGORY not in {item["id"] for item in public.get(API + "/categories").json()}
    refused = public.get(f"{API}/categories/{CATEGORY}/models/{MODEL}/policies")
    assert (refused.status_code, refused.json()["code"]) == (404, "category_not_found")


def test_the_same_models_are_served_on_your_own_computer(make_client):
    local = make_client(license_text="CC BY-NC-SA 4.0")
    assert CATEGORY in {item["id"] for item in local.get(API + "/categories").json()}
