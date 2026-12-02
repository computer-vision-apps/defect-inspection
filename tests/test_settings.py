"""Runtime settings: safe defaults, validated overrides and the stricter public-demo mode."""
from pathlib import Path

import pytest

from backend.inspection.common import ROOT
from backend.settings import MAX_DEMO_TTL_MINUTES, load_settings

DEMO = {"DEFECT_MODE": "demo", "DEFECT_ALLOWED_HOSTS": "Bench.example.org, www.bench.example.org"}


def test_local_defaults_are_for_one_person_on_their_own_computer():
    settings = load_settings({})
    assert (settings.mode, settings.demo) == ("local", False)
    assert (settings.ttl_minutes, settings.requests_per_minute) == (None, None)
    assert settings.artifacts_dir == ROOT / "artifacts" and settings.data_root == ROOT / ".local" / "data"
    assert settings.allowed_hosts == ()


def test_local_mode_can_point_at_other_model_and_data_folders(tmp_path: Path):
    env = {"DEFECT_ARTIFACTS_DIR": str(tmp_path / "models"), "DEFECT_DATA_ROOT": str(tmp_path / "data")}
    settings = load_settings(env)
    assert settings.artifacts_dir == tmp_path / "models" and settings.data_root == tmp_path / "data"


def test_demo_mode_needs_host_names_and_applies_tight_limits():
    settings = load_settings(DEMO)
    assert settings.demo and settings.allowed_hosts == ("bench.example.org", "www.bench.example.org")
    assert (settings.ttl_minutes, settings.items_per_job, settings.job_seconds) == (MAX_DEMO_TTL_MINUTES, 6, 20.0)
    assert settings.max_upload_bytes == 6 * 1024 * 1024 and settings.max_active_jobs == 2
    assert settings.requests_per_minute == 60 and settings.onnx_threads == 2


@pytest.mark.parametrize("env, message", [
    ({"DEFECT_MODE": "production"}, "DEFECT_MODE"),
    ({"DEFECT_MODE": "demo"}, "DEFECT_ALLOWED_HOSTS"),
    ({**DEMO, "DEFECT_TTL_MINUTES": "31"}, "DEFECT_TTL_MINUTES"),
    ({**DEMO, "DEFECT_TTL_MINUTES": "0"}, "DEFECT_TTL_MINUTES"),
    ({**DEMO, "DEFECT_JOB_SECONDS": "soon"}, "whole number"),
    ({**DEMO, "DEFECT_MAX_UPLOAD_BYTES": "99999999"}, "DEFECT_MAX_UPLOAD_BYTES"),
    ({**DEMO, "DEFECT_ITEMS_PER_JOB": "25"}, "DEFECT_ITEMS_PER_JOB"),
])
def test_unsafe_or_malformed_settings_stop_the_server_from_starting(env: dict[str, str], message: str):
    with pytest.raises(ValueError, match=message):
        load_settings(env)


def test_demo_limits_can_be_tightened_but_not_loosened_past_their_ceilings():
    settings = load_settings({**DEMO, "DEFECT_TTL_MINUTES": "5", "DEFECT_ITEMS_PER_JOB": "3",
                              "DEFECT_REQUESTS_PER_MINUTE": "10", "DEFECT_TRUSTED_PROXIES": "10.0.0.2"})
    assert (settings.ttl_minutes, settings.items_per_job, settings.requests_per_minute) == (5, 3, 10)
    assert settings.trusted_proxies == ("10.0.0.2",)


def test_the_database_folder_can_be_moved_off_the_application_folder(tmp_path: Path):
    assert load_settings({}).state_dir == ROOT / ".local"
    assert load_settings({"DEFECT_STATE_DIR": str(tmp_path / "state")}).state_dir == tmp_path / "state"
    assert load_settings({**DEMO, "DEFECT_STATE_DIR": str(tmp_path / "state")}).state_dir == tmp_path / "state"
