"""Typed local API for catalog, jobs, findings, reviews and evaluation."""
import re
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .common import png
from .identity import COOKIE, Note, Owner, cookie
from .routes_real import SYNTHETIC, submit_real
from .store import Denied
from .synthetic.tray import DEMO_IDS, HEIGHT, RIGHTS, WIDTH, read_photo

router = APIRouter(prefix="/api/v1")
TRAY_ASSET = r"B0[1-8]-P(?:0[1-9]|1[0-2])-V[12]"
AssetId = Annotated[str, StringConstraints(pattern=f"^{TRAY_ASSET}$")]
# Any photo a finding can belong to: a catalog tray view, an upload or a dataset sample.
FINDING_ASSET = f"^(?:{TRAY_ASSET}|u-[0-9a-f]{{32}}|s-[A-Za-z0-9_.-]{{1,64}})$"
FindingAsset = Annotated[str, StringConstraints(pattern=FINDING_ASSET)]
CategoryName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
JobId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
RequestKey = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{16,80}$")]
TRAY_MODELS = ("reference-v1", "regional-logistic-v1")
ModelVersion = Literal["reference-v1", "regional-logistic-v1"]
ModelName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Submission(Input):
    category: CategoryName = SYNTHETIC
    assetIds: list[str] = Field(min_length=1, max_length=24)
    modelVersion: ModelName
    requestKey: RequestKey
    policyVersion: int | None = Field(default=None, ge=1, le=50)

    @model_validator(mode="after")
    def unique_views(self):
        if len(set(self.assetIds)) != len(self.assetIds):
            raise ValueError("Duplicate asset ids")
        return self


class Attempt(Input):
    expectedAttempt: int = Field(ge=1, le=5)


class Review(Input):
    assetId: FindingAsset
    expectedVersion: int = Field(ge=0, le=20)
    disposition: Literal["accept", "reject", "hold"]
    reason: Note


class Annotation(Input):
    expectedVersion: int = Field(ge=0, le=30)
    label: Literal["roi", "missing_insert", "surface_damage"]
    box: list[int] = Field(min_length=4, max_length=4)
    note: Note

    @model_validator(mode="after")
    def inside_photo(self):
        x, y, w, h = self.box
        if not (x >= 0 and y >= 0 and w > 0 and h > 0 and x+w <= WIDTH and y+h <= HEIGHT):
            raise ValueError("Box outside photograph")
        return self


def catalog_asset(request: Request, asset_id: str):
    item = request.app.state.assets.get(asset_id)
    if item is None:
        raise Denied(404, "asset_not_found")
    return item


@router.post("/session", status_code=204)
def session(request: Request):
    response = Response(status_code=204)
    if cookie(request) is None:
        settings = request.app.state.settings
        lifetime = (settings.ttl_minutes or 30 * 24 * 60) * 60  # the demo forgets people when it deletes their data
        response.set_cookie(COOKIE, secrets.token_urlsafe(32), httponly=True, samesite="strict", max_age=lifetime,
                            secure=settings.demo)
    return response


@router.get("/dataset")
def dataset(request: Request, _owner: Owner):
    return {"assets": list(request.app.state.assets.values()), "sha256": request.app.state.dataset_hash,
            "width": WIDTH, "height": HEIGHT, "rights": RIGHTS, "demoIds": DEMO_IDS}


@router.get("/dataset/{asset_id}/photo")
def photo(asset_id: AssetId, request: Request, _owner: Owner):
    asset = catalog_asset(request, asset_id)
    return Response(png(read_photo(asset)), media_type="image/png")


@router.get("/dataset/{asset_id}/annotations")
def annotations(asset_id: AssetId, request: Request, owner: Owner):
    catalog_asset(request, asset_id)
    return request.app.state.store.annotations(owner, asset_id)


@router.post("/dataset/{asset_id}/annotations", status_code=201)
def annotate(asset_id: AssetId, body: Annotation, request: Request, owner: Owner):
    catalog_asset(request, asset_id)
    store = request.app.state.store
    store.annotate(owner, asset_id, body.model_dump())
    return store.annotations(owner, asset_id)


@router.get("/inspections")
def jobs(request: Request, owner: Owner):
    return request.app.state.store.list_jobs(owner)


@router.post("/inspections", status_code=202)
def submit(body: Submission, request: Request, owner: Owner):
    state = request.app.state
    job_id = (submit_tray if body.category == SYNTHETIC else submit_real)(body, request, owner)
    state.worker.wake.set()
    return JSONResponse(state.store.get_job(owner, job_id), status_code=202,
                        headers={"Location": f"/api/v1/inspections/{job_id}"})


def submit_tray(body: Submission, request: Request, owner: str) -> str:
    state = request.app.state
    if body.modelVersion not in TRAY_MODELS or body.policyVersion is not None:
        raise Denied(404, "model_not_found")
    if len(body.assetIds) > state.settings.items_per_job:
        raise Denied(422, "too_many_photos")
    for asset in body.assetIds:
        if not re.fullmatch(TRAY_ASSET, asset):
            raise Denied(422, "invalid_request")
        catalog_asset(request, asset)
    model = state.models[body.modelVersion]
    return state.store.submit(owner, body.requestKey, body.assetIds, (model.version, model.artifact_hash),
                              capacity=state.settings.max_active_jobs)


@router.get("/inspections/{job_id}")
def job(job_id: JobId, request: Request, owner: Owner):
    return request.app.state.store.get_job(owner, job_id)


@router.post("/inspections/{job_id}/cancel")
def cancel(job_id: JobId, body: Attempt, request: Request, owner: Owner):
    store = request.app.state.store
    store.cancel(owner, job_id, body.expectedAttempt)
    return store.get_job(owner, job_id)


def current_model_hash(state, job: dict) -> str | None:
    """The hash of the model file a retry would run now, or None if that model is gone."""
    if job["category"] == SYNTHETIC:
        current = state.models.get(job["modelVersion"])
        return current.artifact_hash if current else None
    record = state.library.categories.get(job["category"])
    entry = record.models.get(job["modelVersion"]) if record else None
    return entry.sha256 if entry else None


@router.post("/inspections/{job_id}/retry", status_code=202)
def retry(job_id: JobId, body: Attempt, request: Request, owner: Owner):
    state = request.app.state
    job = state.store.get_job(owner, job_id)
    state.store.retry(owner, job_id, body.expectedAttempt, current_model_hash(state, job))
    state.worker.wake.set()
    return state.store.get_job(owner, job_id)


@router.patch("/inspections/{job_id}/review")
def review(job_id: JobId, body: Review, request: Request, owner: Owner):
    store = request.app.state.store
    store.review(owner, job_id, body.model_dump())
    return store.get_job(owner, job_id)


@router.get("/inspections/{job_id}/findings/{asset_id}/{kind}")
def evidence(job_id: JobId, asset_id: FindingAsset, kind: Literal["aligned", "overlay"], request: Request,
             owner: Owner):
    image = request.app.state.store.image(owner, job_id, asset_id, kind == "overlay")
    return Response(image, media_type="image/png")


@router.get("/models/{version}/evaluation")
def evaluation(version: ModelVersion, request: Request, _owner: Owner):
    state = request.app.state
    report = state.report
    if report is None:
        raise Denied(503, "evaluation_unavailable")
    return {"version": version, "evaluatedAt": report["evaluatedAt"], "environment": report["environment"],
            "datasetSha256": report["datasetSha256"], "testBatches": report["testBatches"],
            "results": report["models"][version], "calibration": state.calibration["models"][version]["tradeoffs"],
            "trainBatches": state.calibration["trainBatches"],
            "validationBatches": state.calibration["validationBatches"]}
