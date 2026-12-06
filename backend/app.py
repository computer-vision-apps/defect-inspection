"""The Quality Bench service: the API and the same-origin web app."""
import json
import logging
import os
import re
import sqlite3
import sys
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

import cv2 as cv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .inspection.boundary import BoundaryConfig, LocalBoundary
from .inspection.categories import Artifacts
from .inspection.common import ROOT
from .inspection.policies import PolicyStore
from .inspection.real import RealInspector, Samples
from .inspection.routes import router
from .inspection.routes_real import router as real_router
from .inspection.store import Denied, Store
from .inspection.synthetic.models import EVIDENCE, load_models
from .inspection.synthetic.tray import load_dataset
from .inspection.uploads import UploadStore
from .inspection.worker import Worker, inspect
from .settings import Settings, load_settings

LOG = logging.getLogger(__name__)
DIST = ROOT / "dist"


def local_db(state_dir: Path = ROOT / ".local") -> Path:
    tag = os.environ.get("DEFECT_TEST_RUN")
    if tag is None:
        return state_dir / "inspection.sqlite3"
    if not re.fullmatch(r"[a-z0-9-]{1,50}", tag):
        raise ValueError("Invalid isolated test run name")
    return ROOT / ".local" / "test-runs" / tag / "inspection.sqlite3"


@contextmanager
def worker_lock(database: Path):
    database.parent.mkdir(parents=True, exist_ok=True)
    path = database.with_suffix(".lock")
    with path.open("a+b") as handle:
        handle.seek(0)
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415 - platform-specific module
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl  # noqa: PLC0415 - platform-specific module
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield


def read_report(dataset_hash, models):
    path = EVIDENCE / "evaluation-v1.json"
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        raw = stream.read(262_145)
    if len(raw) > 262_144:
        raise ValueError("Oversized evaluation report")
    report = json.loads(raw)
    if report["schemaVersion"] != 1 or report["datasetSha256"] != dataset_hash:
        raise ValueError("Evaluation dataset mismatch")
    for version, model in models.items():
        if report["models"][version]["modelSha256"] != model.artifact_hash:
            raise ValueError("Evaluation model mismatch")
    return report


def create_app(database: Path | None = None, process=inspect, settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else load_settings(os.environ)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        cv.setNumThreads(1)
        assets, dataset_hash = load_dataset()
        models, calibration = load_models(dataset_hash)
        report = read_report(dataset_hash, models)
        store = Store(database if database is not None else local_db(config.state_dir))
        library = Artifacts(config.artifacts_dir, config.onnx_threads, allow_non_commercial=not config.demo)
        with worker_lock(store.path):
            store.setup()
            uploads = UploadStore(store)
            samples = Samples(config.data_root, library, allow_non_commercial=not config.demo)
            real = RealInspector(library, uploads, samples)
            worker = Worker(store, assets, models, process, real=real, job_seconds=config.job_seconds,
                            ttl_minutes=config.ttl_minutes)
            app.state.assets, app.state.dataset_hash = assets, dataset_hash
            app.state.models, app.state.calibration, app.state.report = models, calibration, report
            app.state.store, app.state.worker, app.state.settings = store, worker, config
            app.state.library, app.state.uploads, app.state.samples = library, uploads, samples
            app.state.policies = PolicyStore(store)
            worker.thread.start()
            try:
                yield
            finally:
                worker.close()

    app = FastAPI(title="Visual Quality & Defect Inspection", version="0.1.0",
                  docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(LocalBoundary, config=BoundaryConfig(
        upload_bytes=config.max_upload_bytes, allowed_hosts=config.allowed_hosts,
        trusted_proxies=config.trusted_proxies, requests_per_minute=config.requests_per_minute, public=config.demo))
    app.include_router(router)
    app.include_router(real_router)
    install_error_handlers(app)
    install_pages(app)
    return app


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(Denied)
    def denied(_request: Request, exc: Denied):
        headers = {"Retry-After": "1"} if exc.code == "queue_full" else None
        return JSONResponse({"code": exc.code}, status_code=exc.status, headers=headers)

    @app.exception_handler(RequestValidationError)
    def invalid(_request: Request, exc: RequestValidationError):
        return JSONResponse({"code": "invalid_request", "fields": [list(error["loc"]) for error in exc.errors()]},
                            status_code=422)

    @app.exception_handler(sqlite3.OperationalError)
    def storage_error(_request: Request, _exc: sqlite3.OperationalError):
        LOG.error("Inspection database operation failed")
        return JSONResponse({"code": "storage_unavailable"}, status_code=503)


def install_pages(app: FastAPI) -> None:
    @app.get("/health/live")
    def liveness() -> dict[str, str]:
        return {"project": "quality-bench", "status": "ok"}

    @app.get("/health/ready")
    def readiness():
        if not app.state.worker.thread.is_alive():
            return JSONResponse({"project": "quality-bench", "status": "unavailable"}, status_code=503)
        return {"project": "quality-bench", "status": "ready", "evaluation": app.state.report is not None}

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return FileResponse(ROOT / "public" / "favicon.ico", media_type="image/x-icon")

    @app.get("/", include_in_schema=False)
    def index():
        if not (DIST / "index.html").is_file():
            return JSONResponse({"code": "build_workspace"}, status_code=503)
        return FileResponse(DIST / "index.html")

    for folder in ("assets", "playback"):
        directory = DIST / folder
        if directory.is_dir():
            app.mount(f"/{folder}", StaticFiles(directory=directory), name=f"workspace-{folder}")


app = create_app()
