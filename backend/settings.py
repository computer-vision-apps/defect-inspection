"""Runtime settings read once from environment variables, with every value validated.

`DEFECT_MODE=local` (the default) is for one person on their own computer. `DEFECT_MODE=demo` is the public
demonstration: short retention, rate limits, a host allow-list and a visible warning banner.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .inspection.common import ROOT

LOCAL, DEMO = "local", "demo"
MAX_DEMO_TTL_MINUTES = 30


@dataclass(frozen=True)
class Settings:
    mode: str = LOCAL
    artifacts_dir: Path = ROOT / "artifacts"
    data_root: Path = ROOT / ".local" / "data"
    state_dir: Path = ROOT / ".local"  # where the database lives
    allowed_hosts: tuple[str, ...] = ()
    trusted_proxies: tuple[str, ...] = ()
    max_upload_bytes: int = 12 * 1024 * 1024
    items_per_job: int = 24
    job_seconds: float = 60.0
    ttl_minutes: int | None = None  # demo: how long uploads, jobs and reviews are kept
    requests_per_minute: int | None = None  # demo: per client, before any body is read
    max_active_jobs: int = 4
    onnx_threads: int = 0

    @property
    def demo(self) -> bool:
        return self.mode == DEMO


def _int(env: Mapping[str, str], name: str, default: int | None, low: int, high: int) -> int | None:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a whole number") from exc
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


def _list(env: Mapping[str, str], name: str) -> tuple[str, ...]:
    return tuple(part.strip().lower() for part in env.get(name, "").split(",") if part.strip())


def _path(env: Mapping[str, str], name: str, default: Path) -> Path:
    raw = env.get(name)
    return Path(raw).expanduser().resolve() if raw else default


def load_settings(env: Mapping[str, str]) -> Settings:
    mode = env.get("DEFECT_MODE", LOCAL)
    if mode not in (LOCAL, DEMO):
        raise ValueError("DEFECT_MODE must be 'local' or 'demo'")
    base = Settings(mode=mode)
    artifacts = _path(env, "DEFECT_ARTIFACTS_DIR", base.artifacts_dir)
    data = _path(env, "DEFECT_DATA_ROOT", base.data_root)
    state = _path(env, "DEFECT_STATE_DIR", base.state_dir)
    if mode == LOCAL:
        return Settings(mode=LOCAL, artifacts_dir=artifacts, data_root=data, state_dir=state,
                        onnx_threads=_int(env, "DEFECT_ONNX_THREADS", 0, 0, 64) or 0)
    hosts = _list(env, "DEFECT_ALLOWED_HOSTS")
    if not hosts:
        raise ValueError("DEFECT_ALLOWED_HOSTS is required in demo mode (comma-separated host names)")
    return Settings(
        mode=DEMO, artifacts_dir=artifacts, data_root=data, state_dir=state, allowed_hosts=hosts,
        trusted_proxies=_list(env, "DEFECT_TRUSTED_PROXIES"),
        max_upload_bytes=_int(env, "DEFECT_MAX_UPLOAD_BYTES", 6 * 1024 * 1024, 64 * 1024, 12 * 1024 * 1024) or 0,
        items_per_job=_int(env, "DEFECT_ITEMS_PER_JOB", 6, 1, 24) or 0,
        job_seconds=float(_int(env, "DEFECT_JOB_SECONDS", 20, 5, 60) or 0),
        ttl_minutes=_int(env, "DEFECT_TTL_MINUTES", MAX_DEMO_TTL_MINUTES, 1, MAX_DEMO_TTL_MINUTES),
        requests_per_minute=_int(env, "DEFECT_REQUESTS_PER_MINUTE", 60, 1, 6000),
        max_active_jobs=_int(env, "DEFECT_MAX_ACTIVE_JOBS", 2, 1, 16) or 0,
        onnx_threads=_int(env, "DEFECT_ONNX_THREADS", 2, 0, 64) or 0,
    )
