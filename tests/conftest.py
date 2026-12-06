"""Shared fixtures: a running app on a temporary database with the small demo category (no downloads)."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.settings import Settings
from tools.demo_category import build_artifacts, build_dataset

LOCAL_BASE = "http://127.0.0.1:8060"


@pytest.fixture
def make_client(tmp_path: Path):
    """Build clients for apps with different settings. `base` is the address the client pretends to use."""
    stack: list[TestClient] = []

    def build(base: str = LOCAL_BASE, license_text: str = "CC BY 4.0", **overrides) -> TestClient:
        data_hash = build_dataset(tmp_path / "data", license_text)
        settings = Settings(artifacts_dir=build_artifacts(tmp_path / "artifacts", data_hash, license_text),
                            data_root=tmp_path / "data", **overrides)
        client = TestClient(create_app(tmp_path / f"db-{len(stack)}.sqlite3", settings=settings), base_url=base)
        client.__enter__()
        stack.append(client)
        assert client.post("/api/v1/session").status_code == 204
        return client

    yield build
    for client in stack:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()
