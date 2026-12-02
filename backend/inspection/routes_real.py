"""API for real product categories: the catalog, uploaded photos, threshold policies and validation scores."""
import json
import math
import re
from typing import Annotated, Any
from urllib.parse import unquote

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from . import policy
from .categories import CategoryRecord, ModelEntry
from .common import ROOT
from .identity import Note, Owner
from .policies import BUILT_IN
from .real import ASSET_ID, SAMPLE_ID
from .store import Denied
from .uploads import UPLOAD_ID, sniff

router = APIRouter(prefix="/api/v1")
Name = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
UploadId = Annotated[str, StringConstraints(pattern=UPLOAD_ID.pattern)]
SampleId = Annotated[str, StringConstraints(pattern=SAMPLE_ID.pattern)]
SYNTHETIC = "synthetic-tray"
REPORTS = ROOT / "evidence" / "real"
MAX_REPORT_BYTES = 2 * 1024 * 1024
FILE_NAME = re.compile(r"[^\w .()-]")


class PolicyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expectedVersion: int = Field(ge=1, le=50)
    low: float = Field(ge=0, le=1e6)
    high: float = Field(ge=0, le=1e6)
    note: Note

    @model_validator(mode="after")
    def ordered(self):
        if not (math.isfinite(self.low) and math.isfinite(self.high) and self.low <= self.high):
            raise ValueError("low must not exceed high")
        return self


def find(request: Request, category: str, version: str | None = None) -> tuple[CategoryRecord, ModelEntry | None]:
    library = request.app.state.library
    record = library.categories.get(category)
    if record is None or not library.usable(category):
        raise Denied(404, "category_not_found")
    if version is None:
        return record, None
    entry = next((item for item in library.usable(category) if item.version == version), None)
    if entry is None:
        raise Denied(404, "model_not_found")
    return record, entry


def built_in(request: Request, record: CategoryRecord, version: str) -> dict[str, Any]:
    default = request.app.state.library.default_policy(record.id, version)
    assert default is not None  # `find` only returns calibrated models
    return {"version": BUILT_IN, "low": default["low"], "high": default["high"], "builtIn": True,
            "note": "Chosen on the validation split", "counts": default["counts"], "createdAt": None}


def policy_list(request: Request, owner: str, record: CategoryRecord, version: str) -> list[dict[str, Any]]:
    saved = request.app.state.policies.list(owner, record.id, version)
    return [built_in(request, record, version), *({**item, "builtIn": False} for item in saved)]


def resolve_policy(request: Request, owner: str, record: CategoryRecord, version: str,
                   wanted: int | None) -> dict[str, Any]:
    """The thresholds a job will use, copied now so later saves cannot change a running job."""
    for item in policy_list(request, owner, record, version):
        if item["version"] == (wanted or BUILT_IN):
            return {"version": item["version"], "low": item["low"], "high": item["high"]}
    raise Denied(404, "policy_not_found")


def model_summary(request: Request, record: CategoryRecord, entry: ModelEntry) -> dict[str, Any]:
    return {"version": entry.version, "family": entry.family, "sha256": entry.sha256,
            "defaultPolicy": built_in(request, record, entry.version)}


@router.get("/config")
def config(request: Request):
    settings = request.app.state.settings
    return {"mode": settings.mode, "maxUploadBytes": settings.max_upload_bytes,
            "itemsPerJob": settings.items_per_job, "ttlMinutes": settings.ttl_minutes}


@router.get("/categories")
def categories(request: Request, _owner: Owner):
    state = request.app.state
    tray = [{"version": version, "family": "tray", "sha256": model.artifact_hash, "defaultPolicy": None}
            for version, model in state.models.items()]
    found = [{"id": SYNTHETIC, "kind": "synthetic", "dataset": "synthetic", "datasetCategory": "tray",
              "license": "Original generated fixtures", "trainImages": 0, "samples": 0, "models": tray}]
    for record in state.library.categories.values():
        usable = state.library.usable(record.id)
        if usable:
            found.append({"id": record.id, "kind": "real", "dataset": record.dataset,
                          "datasetCategory": record.dataset_category, "license": record.license,
                          "trainImages": record.trained_images, "samples": len(state.samples.listing(record)),
                          "models": [model_summary(request, record, entry) for entry in usable]})
    return found


@router.get("/categories/{category}/samples")
def samples(category: Name, request: Request, _owner: Owner):
    record, _ = find(request, category)
    return request.app.state.samples.listing(record)


@router.get("/categories/{category}/samples/{asset}/photo")
def sample_photo(category: Name, asset: SampleId, request: Request, _owner: Owner):
    record, _ = find(request, category)
    data = request.app.state.samples.photo(record, asset)
    return Response(data, media_type="image/png" if data.startswith(b"\x89PNG") else "image/jpeg")


@router.get("/categories/{category}/models/{version}/validation")
def validation(category: Name, version: Name, request: Request, _owner: Owner):
    record, entry = find(request, category, version)
    body = request.app.state.library.validation(record.id)
    assert body is not None and entry is not None
    scores = body["models"][version]["scores"]
    images = [{"id": name, "label": info["label"], "defectType": info["defectType"], "score": scores.get(name)}
              for name, info in sorted(body["images"].items())]
    return {"category": record.id, "model": version, "images": images}


@router.get("/categories/{category}/models/{version}/policies")
def policies(category: Name, version: Name, request: Request, owner: Owner):
    record, _ = find(request, category, version)
    return policy_list(request, owner, record, version)


@router.post("/categories/{category}/models/{version}/policies", status_code=201)
def save_policy(category: Name, version: Name, body: PolicyBody, request: Request, owner: Owner):
    record, _ = find(request, category, version)
    state = request.app.state
    validation_set = state.library.validation(record.id)
    assert validation_set is not None
    info, scores = validation_set["images"], validation_set["models"][version]["scores"]
    names = sorted(info)
    counts = policy.count([scores.get(n) for n in names], [info[n]["label"] == "defect" for n in names],
                          body.low, body.high).as_dict()
    state.policies.add(owner, record.id, version, body.expectedVersion, low=body.low, high=body.high,
                       note=body.note, counts=counts)
    return policy_list(request, owner, record, version)


@router.get("/categories/{category}/evaluation")
def evaluation(category: Name, request: Request, _owner: Owner):
    record, _ = find(request, category)
    path = REPORTS / f"{record.id}.json"
    if not path.is_file() or path.stat().st_size > MAX_REPORT_BYTES:
        raise Denied(404, "evaluation_unavailable")
    report = json.loads(path.read_bytes())
    if report.get("dataManifestSha256") != record.data_manifest_sha256:
        raise Denied(404, "evaluation_unavailable")
    return JSONResponse(report)


def clean_name(raw: str | None) -> str:
    """A display name for an upload: URL-decoded, without any folder part or unusual characters."""
    decoded = unquote(raw or "photo", errors="replace")
    name = FILE_NAME.sub("_", decoded.replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")[:80]
    return name or "photo"


@router.post("/uploads", status_code=201)
async def add_upload(request: Request, owner: Owner):
    data = await request.body()
    name = clean_name(request.headers.get("x-file-name"))
    return await run_in_threadpool(request.app.state.uploads.add, owner, name, data)


@router.get("/uploads")
def list_uploads(request: Request, owner: Owner):
    return request.app.state.uploads.list(owner)


@router.get("/uploads/{upload_id}/photo")
def upload_photo(upload_id: UploadId, request: Request, owner: Owner):
    _, data = request.app.state.uploads.content(owner, upload_id)
    return Response(data, media_type=f"image/{sniff(data).kind}")


@router.delete("/uploads/{upload_id}", status_code=204)
def delete_upload(upload_id: UploadId, request: Request, owner: Owner):
    request.app.state.uploads.delete(owner, upload_id)
    return Response(status_code=204)


def check_assets(request: Request, owner: str, record: CategoryRecord, assets: list[str]) -> None:
    state = request.app.state
    if len(assets) > state.settings.items_per_job:
        raise Denied(422, "too_many_photos")
    for asset in assets:
        if not ASSET_ID.fullmatch(asset):
            raise Denied(422, "invalid_request")
        if asset.startswith("u-") and not state.uploads.exists(owner, asset):
            raise Denied(404, "upload_not_found")
        if asset.startswith("s-") and not state.samples.has(record, asset):
            raise Denied(404, "sample_not_found")


def submit_real(body, request: Request, owner: str) -> str:
    """Queue a job for a real category. `body` is the validated submission from routes.py."""
    state = request.app.state
    record, entry = find(request, body.category, body.modelVersion)
    assert entry is not None
    check_assets(request, owner, record, body.assetIds)
    rule = resolve_policy(request, owner, record, entry.version, body.policyVersion)
    return state.store.submit(owner, body.requestKey, body.assetIds, (entry.version, entry.sha256),
                              category=record.id, policy=rule, capacity=state.settings.max_active_jobs)
