# Architecture

For engineers who want to understand, run or extend the project. Users should start with the
[user guide](user-guide.md).

Contents: [Overview](#1-overview) · [Components](#2-components) · [Data flow](#3-data-flow) ·
[API reference](#4-api-reference) · [Data model](#5-data-model) · [Model cards](#model-cards) ·
[Design decisions](#7-design-decisions) · [Security and privacy](#8-security-and-privacy) · [Testing](#9-testing) ·
[Deployment](#10-deployment) · [Appendix A: traceability](#appendix-a-requirements-traceability) ·
[Appendix B: dated checks](#appendix-b-dated-checks)

## 1. Overview

Quality Bench is a single Python service with a React front end. It scores photos of manufactured parts for
anomalies using models fitted offline on photos of good parts only, then stores a person's decision next to the
model's suggestion.

```mermaid
flowchart LR
    subgraph Offline["Offline, on a developer machine"]
        D[tools.data<br/>download, verify, split] --> F[tools.fit<br/>PaDiM, PatchCore, reference]
        F --> C[tools.calibrate<br/>thresholds from validation]
        C --> E[tools.evaluate<br/>frozen test split]
    end
    F --> A[(artifacts/<br/>.npz + ONNX + manifest)]
    C --> A
    E --> R[(evidence/real/*.json)]
    subgraph Server["FastAPI service (one process)"]
        B[Boundary<br/>host, origin, limits] --> API[Routes]
        API --> S[(SQLite)]
        W[Worker thread] --> S
        W --> I[RealInspector]
        I --> L[Detectors<br/>ONNX Runtime + NumPy]
    end
    A --> L
    R --> API
    UI[React app<br/>same origin] --> B
```

The service runs on your own computer by default. A public demo mode (`DEFECT_MODE=demo`) adds host allow-listing,
retention limits and request limits. See [deployment](#10-deployment).

## 2. Components

| Component | Responsibility | Code |
| --- | --- | --- |
| Boundary | Accepts only expected hosts and origins, applies request limits and body caps before any body is read, adds security headers | [`boundary.py`](../backend/inspection/boundary.py), [`admission.py`](../backend/inspection/admission.py) |
| Identity | Turns the per-browser cookie into a hash that owns every saved record | [`identity.py`](../backend/inspection/identity.py) |
| Routes | HTTP contract: tray routes and real-category routes | [`routes.py`](../backend/inspection/routes.py), [`routes_real.py`](../backend/inspection/routes_real.py) |
| Store | SQLite state: jobs, findings, review history, uploads, policies, annotations; the purge | [`store.py`](../backend/inspection/store.py), [`migrations/`](../backend/inspection/migrations/) |
| Worker | One thread that claims queued jobs and processes photos one at a time, with a deadline | [`worker.py`](../backend/inspection/worker.py) |
| Inspector | Loads an upload or sample, runs the detector, applies the job's thresholds, draws the overlay | [`real.py`](../backend/inspection/real.py) |
| Detectors | PaDiM, PatchCore, reference difference, the ONNX backbone and the artifact format | [`detection/`](../backend/inspection/detection/) |
| Categories | Finds fitted models, checks their hashes, loads detectors lazily, reads validation scores | [`categories.py`](../backend/inspection/categories.py) |
| Policies | Threshold arithmetic and saved versions | [`policy.py`](../backend/inspection/policy.py), [`policies.py`](../backend/inspection/policies.py) |
| Uploads | Header checks and storage of uploaded photos | [`uploads.py`](../backend/inspection/uploads.py) |
| Settings | Reads and validates environment variables | [`settings.py`](../backend/settings.py), [`serve.py`](../backend/serve.py) |
| Synthetic tray | The original anchor-based pipeline and generated fixtures | [`synthetic/`](../backend/inspection/synthetic/) |
| Tools | Data download, fitting, calibration, evaluation, result table | [`tools/`](../tools/) |
| Web | React app, one screen per feature | [`web/`](../web/), text in [`public/defect-inspection.model.json`](../public/defect-inspection.model.json) |

Modules depend downwards: routes use the store and inspector, the inspector uses categories and detectors, detectors
use only NumPy, OpenCV and ONNX Runtime. Detectors do not import the web layer or the store.

## 3. Data flow

1. The browser calls `POST /api/v1/session` and receives an opaque cookie. Every record it creates is owned by the
   SHA-256 of that cookie.
2. It uploads photos (`POST /uploads`). The boundary rejects a wrong content type or an oversized body from the
   headers, then streams the body against the byte cap. The upload module reads the image size from the file header
   before decoding, rejects anything outside 32 to 16 million pixels, then stores the bytes.
3. It starts a batch (`POST /inspections`) naming a category, model, photos and a threshold version. The server
   resolves the version to its two numbers and **copies them into the job**, along with the model file's hash. A
   repeated request key returns the same job.
4. The worker claims the job and, for each photo not yet finished: loads it, runs the detector, takes the maximum of
   the anomaly map as the score, classifies it with the job's thresholds, draws the overlay and saves the finding
   in one transaction that also checks the job is still running at this attempt.
5. The browser polls the job. Cancel and retry change the attempt, which makes a late write from the old attempt fail.
6. The reviewer saves a decision (`PATCH /review`). It is appended as a new version, guarded by the version the
   reviewer last saw.

Failure behaviour: if a model file's hash differs from the job's, the job fails with `model_changed`. A server restart
marks running jobs failed (`worker_interrupted`), and retry resumes them. The worker never retries on its own.

## 4. API reference

All routes are under `/api/v1`. Errors are `{"code": "<stable_code>"}` with a status code, and validation errors add
the failing `fields`. A browser identifies itself with the cookie from `POST /session`.

| Route | Purpose |
| --- | --- |
| `POST /session` | Issue or reuse the cookie (204) |
| `GET /config` | Mode, upload limit, photos per batch, retention minutes |
| `GET /categories` | Kinds of part with their calibrated models and default thresholds |
| `GET /categories/{c}/samples`, `…/samples/{id}/photo` | Test-split sample photos, if the data is installed |
| `GET /categories/{c}/models/{m}/validation` | Validation scores and labels for the threshold explorer |
| `GET`, `POST /categories/{c}/models/{m}/policies` | List or append threshold versions |
| `GET /categories/{c}/evaluation` | The held-out report for a category |
| `POST /uploads`, `GET /uploads`, `GET`/`DELETE /uploads/{id}…` | Add, list, show, remove your photos |
| `POST /inspections`, `GET /inspections`, `GET /inspections/{id}` | Start, list, read batches |
| `POST /inspections/{id}/cancel`, `…/retry` | Guarded by `expectedAttempt` |
| `PATCH /inspections/{id}/review` | Append a decision, guarded by `expectedVersion` |
| `GET /inspections/{id}/findings/{asset}/{aligned\|overlay}` | Saved PNGs |
| `GET /dataset…`, `GET /models/{v}/evaluation` | Tray dataset and tray evaluation |
| `GET /health/live`, `GET /health/ready` | Liveness and readiness (outside `/api/v1`) |

**Upload a photo.** The body is the raw image, not JSON or multipart.

```http
POST /api/v1/uploads
Content-Type: image/jpeg
X-File-Name: board-17.jpg        (URL-encoded, shown to you only)

<bytes>
```
```json
201 {"id": "u-4f6c…", "name": "board-17.jpg", "kind": "jpeg", "size": 261120, "width": 1500, "height": 1000,
     "createdAt": "2026-12-01T21:20:11.402+00:00"}
```
Refusals: `415 image_required`, `415 unsupported_image`, `413 body_too_large`, `413 image_too_large`,
`422 image_too_small`, `429 upload_limit`, `429 rate_limited` (demo, with `Retry-After`).

**Start a batch.**

```json
POST /api/v1/inspections
{"category": "visa-pcb1", "assetIds": ["u-4f6c…", "s-pcb1-a093"], "modelVersion": "padim-r18-v1",
 "policyVersion": 1, "requestKey": "3b0c1a52-9f0e-4c0a-a1d4-0f7e2a9d5b11"}
```
```json
202 Location: /api/v1/inspections/9c1e…
{"id": "9c1e…", "category": "visa-pcb1", "status": "queued", "attempt": 1,
 "policy": {"version": 1, "low": 10.87, "high": 14.08}, "modelVersion": "padim-r18-v1", "findings": []}
```
`assetIds` are `u-…` uploads or `s-…` samples. Errors: `404 category_not_found`, `404 model_not_found`,
`404 upload_not_found`, `404 sample_not_found`, `404 policy_not_found`, `422 too_many_photos`, `409 request_key_conflict`,
`429 queue_full`.

**A finding** (an entry of `findings` when the photo is done; the values are from a real run):

```json
{"assetId": "u-4f6c…", "candidate": "DEFECT_CANDIDATE", "score": 16.166, "low": 10.872, "high": 14.083,
 "reason": null, "box": [594, 177, 46, 45], "size": [640, 480], "alignment": null, "latencyMs": 57.2,
 "policyVersion": 1, "reviews": []}
```
`candidate` is `PASS_CANDIDATE` below `low`, `DEFECT_CANDIDATE` from `high` up, otherwise `REVIEW_REQUIRED`. A missing
score (`reason: "alignment_failed"`) is always `REVIEW_REQUIRED`. `box` is in the pixels of the picture that was
scored, which is the photo resized to at most 640 pixels on its long side.

**Save thresholds.** The server recomputes the counts, so a browser cannot claim better ones.

```json
POST /api/v1/categories/visa-pcb1/models/padim-r18-v1/policies
{"expectedVersion": 1, "low": 10.0, "high": 14.0, "note": "Fewer missed defects"}
```
`201` returns every version. `409 policy_version_changed` means another version was saved first.

## 5. Data model

SQLite in WAL mode, with versioned migrations applied at start (`PRAGMA user_version`). Migration 001 is the tray
schema, 002 adds real categories.

| Table | Holds | Key points |
| --- | --- | --- |
| `jobs` | One batch: the browser that owns it, request key, photo ids, model and its hash, category, the copied thresholds, status, attempt | unique `(owner, request_key)`; status and attempt are checked in every write |
| `findings` | One result per photo of a job, with the aligned and overlay PNGs | primary key `(job_id, asset_id)`; inserted once |
| `review_events` | Append-only decisions | version 1 to 20 per photo; the next version must equal the last seen plus one |
| `uploads` | Uploaded photo bytes, size, dimensions | count and byte limits for each browser |
| `policies` | Saved threshold versions with counts | versions 2 to 50 per `(owner, category, model)`; version 1 is the default from `validation.json` |
| `annotations` | Tray annotation boxes | append-only per photo |

Files on disk: `artifacts/<category>/manifest.json` (model files with SHA-256, configuration, library versions),
`<model>.npz`, `validation.json` (validation scores and default thresholds), and `evidence/real/<category>.json`
(held-out report). A model file is read only after its hash matches the manifest, and `.npz` files are loaded with
`allow_pickle=False`.

## Model cards

All three models are fitted on good photos only, with seed 6081 and the recorded configuration in the category
manifest. The datasets and their licences are in the [dataset register](dataset-register.md). Numbers for every part
and model are in the [README](../README.md#results) and `evidence/real/`.

**PaDiM** ([`padim.py`](../backend/inspection/detection/padim.py), after Defard et al., 2020).
- *Features:* ResNet-18 layers 1 to 3 (ImageNet weights, exported to ONNX), photo resized to 256 × 256, features pooled to
  a 32 × 32 grid of 448-channel vectors, of which 100 random channels are kept.
- *Fit:* a mean and a covariance (plus 0.01 on the diagonal) for each of the 1,024 positions, from all training photos.
  Artifact size is about 41 MB.
- *Score:* the Mahalanobis distance of each patch to its position's Gaussian, upsampled and blurred (σ = 4). The
  photo's score is the maximum.
- *Intended use:* parts photographed from a consistent position, where position-specific normality matters.
- *Known limits:* needs a fixed camera pose; at 256 pixels small defects can vanish; scores are unbounded and not
  probabilities.

**PatchCore** ([`patchcore.py`](../backend/inspection/detection/patchcore.py), after Roth et al., 2022).
- *Features:* layers 2 and 3, each averaged over 3 × 3 neighbours, resized to the 32 × 32 grid (384 channels).
- *Fit:* patches from 200 randomly chosen training photos, reduced to 10% by greedy coreset selection (distances in
  a 128-dimension random projection). The bank is bounded by this fraction.
- *Score:* the distance of each patch to its nearest bank patch. Photo score is the maximum.
- *Intended use:* parts with position-independent texture or varied pose.
- *Known limits:* fitting is slow (13 to 15 minutes per part on the development machine); inference compares each
  patch with the whole bank, so the median is 94 to 106 ms per photo against 20 to 28 ms for PaDiM. Its image AUROC was higher
  than PaDiM's on all six parts (for example `screw` 0.961 against 0.739).

**Reference difference** ([`reference.py`](../backend/inspection/detection/reference.py)).
- *Features:* none learned. One "golden" training photo (the medoid of 150 sampled photos in a 32 × 32 grey space)
  and its 2,000 ORB keypoints.
- *Align:* ratio-test matches, RANSAC homography, rejected with fewer than 15 inliers, a ratio under 0.25 or an
  implausible warp.
- *Score:* brightness is matched by median and spread, then a 5 × 5 tolerant difference is blurred (σ = 3). The
  score is the maximum.
- *Intended use:* flat or asymmetric parts with distinct features, photographed at a similar angle.
- *Known limits:* round or symmetric parts do not align (all of `bottle`, `metal_nut` and `carpet` fail or nearly
  fail); one golden photo cannot represent natural variation.

## 7. Design decisions

**D1. Pretrained features with our own PaDiM and PatchCore.** *Context:* real defects are rare and varied, so a
classifier trained on labelled defects is not an option. *Decision:* use ImageNet features and fit per-patch statistics
on good photos, implemented in NumPy on an ONNX Runtime backbone. *Alternatives:* anomalib (adds PyTorch Lightning to
the runtime); training a classifier (needs defect labels). *Consequences:* no PyTorch at serving time, a 41 MB model per
part, and no ImageNet-fine-tuned features. anomalib was not run as a cross-check.

**D2. Three outcomes from two thresholds, with the thresholds owned by the server.** *Context:* a hard pass/fail
invites over-trust. *Decision:* a score below `low` is a pass candidate, from `high` up a defect candidate, and between
them a person decides; a missing score is always review. The job copies the thresholds it was started with.
*Alternatives:* one threshold; probabilities (the scores are uncalibrated). *Consequences:* changing a threshold never
changes a finished batch, and the review share becomes an explicit dial.

**D3. SQLite with one worker thread.** *Context:* a local tool for one person, with a small public demo.
*Decision:* a durable queue in the same SQLite file, claimed atomically by one worker. *Alternatives:* a broker
(a second store to keep consistent). *Consequences:* throughput is one photo at a time per process, and a second
process on the same database is refused by a file lock.

**D4. Model files are arrays plus a hash, never objects.** *Decision:* `.npz` with `allow_pickle=False`, fixed zip
timestamps so the same fit gives the same bytes, and a SHA-256 check of the whole file before parsing.
*Alternatives:* pickle or torch checkpoints (can run code on load). *Consequences:* a tampered or corrupted file is
refused, and fits are reproducible byte for byte.

**D5. One app, two modes.** *Decision:* `DEFECT_MODE=demo` turns on stricter limits in the same code instead of
a second service. *Consequences:* the demo and local app cannot drift apart. Limits are in-process, so they suit one
container only.

**D6. A React app served by the same FastAPI process.** *Decision:* same-origin pages and API, so no CORS and a strict
content security policy (`script-src 'self'`). All user-facing text lives in one JSON file.

## 8. Security and privacy

Assets: uploaded photos, reviewers' decisions, saved thresholds and the model files. Actors: the person using the app,
other visitors of the same demo, and anyone who can reach the port.

| Control | How it works |
| --- | --- |
| Reachability | The server binds to `127.0.0.1` and refuses any other address unless `DEFECT_MODE=demo`. Host, Origin and Fetch Metadata headers are checked, which blocks other web pages from driving the local app. |
| Ownership | Every record is stored under the hash of the cookie. Cross-browser reads, writes and deletes return 404; tests cover uploads, jobs, reviews and policies. |
| Input | Content type and declared length are checked before the body is read, the body is capped while streaming, image dimensions come from the header before decoding, and file names are decoded and stripped to a safe display name. No archives are accepted. |
| Models | Hash-checked before parsing, no pickle, at most 512 MB. |
| Demo mode | Allowed hosts, `Secure` cookie, HSTS, 30-minute retention, per-visitor rate limit and a cap on concurrent heavy requests before any decoding, bounded limiter state that refuses rather than evicts when full, trusted-proxy handling for `X-Forwarded-For`, and no category or sample from a non-commercial licence. |
| Headers | Content security policy `default-src 'self'`, `nosniff`, no framing, no referrer, `no-store`. |

Data leaving the machine: **none**. The app makes no outbound requests. The fitting tools download datasets and the
backbone weights once (see the register). Logs contain no photo content or request bodies.

Not covered: a hostile image library bug (decoding uses OpenCV), distributed flooding, multi-process rate limits and
accounts. The public demo asks visitors not to upload confidential photos. This is not a security certification.

## 9. Testing

```sh
python -m ruff check .
python -m mypy
python -m pytest --cov            # unit and API tests; the CI gate is 50% total coverage
npm run typecheck && npm run lint && npm run build
npm run test:e2e                  # Playwright; builds a demo category first, no downloads
```

- API tests run the real app on a temporary database with a small reference model fitted on a synthetic board, so they
  need no datasets. They cover uploads, ownership, policies, limits, demo mode and the worker.
- Detector tests check PaDiM against a NumPy covariance and Mahalanobis computation, PatchCore against a brute-force
  nearest neighbour, the coreset for coverage, and the artifact loader for tampering and pickles.
- Browser tests cover upload, heat map, decisions that survive a reload, threshold saving, results, a 320-pixel
  reflow and accessibility scans (axe, WCAG 2.2 AA tags) on every screen. Scans do not replace a manual screen-reader
  pass, which has not been done.
- Tests that depend on downloaded data are marked `realdata` and skipped when it is absent. Exercises for learners are
  marked `exercise` and excluded from the default run.

## 10. Deployment

Local: `python -m backend.serve`, then open `http://127.0.0.1:8060/`. Public demo: see [deploy.md](deploy.md). The
container image was built and run locally on 2026-12-01 (see deploy.md for what was and was not tested).

## Appendix A: Requirements traceability

| Feature | Done when | Code | Status | How it was checked | Risk |
| --- | --- | --- | --- | --- | --- |
| Real parts, not just trays | A user picks a part, uploads a photo and gets a score, outcome and heat map | `real.py`, `routes_real.py`, `web/photos.tsx` | Verified | API tests; browser test; demo smoke run with VisA photos | Models fit one part each |
| Reference model with feature alignment | ORB + RANSAC, "alignment failed" state | `detection/reference.py` | Verified | Unit tests; real run on six parts | Fails on symmetric parts |
| PaDiM | Fitted on good photos only, scores by Mahalanobis distance | `detection/padim.py`, `tools/fit.py` | Verified | Test against NumPy definition; real evaluation | Weak on `capsules` |
| PatchCore | Bounded coreset bank, nearest-neighbour score | `detection/patchcore.py` | Verified | Test against a brute-force nearest neighbour; real evaluation on six parts | Slow to fit and about four times slower per photo than PaDiM |
| Thresholds per part and model, versioned | Chosen on validation, saved without overwriting | `policy.py`, `policies.py`, `web/thresholds.tsx` | Verified | API and browser tests | Small validation sets |
| Held-out real results | AUROC, counts with denominators, recall by defect, latency | `tools/evaluate.py`, `evidence/real/` | Verified | Ran once per part on the frozen test split | One CPU only; no field data |
| Anomaly library comparison | anomalib cross-check | none | Not done | n/a | Own implementation not compared with a reference library |
| Upload with byte and pixel limits, no archives | Limits enforced while streaming | `boundary.py`, `uploads.py` | Verified | API tests, header-fuzz cases | Decoder bugs |
| Public demo mode | Retention, rate limits, banner, host allow-list | `settings.py`, `admission.py`, `boundary.py` | Verified locally | Tests; smoke run on this computer (127.0.0.1) | Not deployed |
| Container and compose | Non-root, health check, HTTPS proxy | `Dockerfile`, `compose.yaml` | Built and run locally | Real batch, limits and health check in the container; compose `app` service started | HTTPS proxy and a real server not run |
| Plain documentation | README, user guide, this file | `docs/` | Done | Banned-term search, link check | Screenshots can go stale |
| Learning pages and exercises | Pages and stubs without solutions | `docs/learning.md`, `exercises/` | Done | Stubs fail until implemented | None |

## Appendix B: Dated checks

All on 2026-12-01. Development machine: Windows 11, AMD Ryzen 7 7840HS, 31 GiB RAM, Python 3.13.15, Node 22.13.1.
Linux checks used `python:3.13-slim` in Docker 29.1.3 (inside WSL). Hosted CI has not run on this branch.

| Check | Command | Result |
| --- | --- | --- |
| Lint, types, dependencies | `ruff check .`, `mypy`, `pip check` | passed on Windows and on Linux |
| Python tests | `pytest --cov` | Windows: 120 passed, 21 exercise tests deselected, 67% total coverage (gate 50%). Linux: 120 passed, 21 exercise tests deselected, 66.6% total coverage |
| Web | `npm run typecheck`, `lint`, `build` | passed on Windows; passed on Linux |
| Browser tests | `npm run test:e2e` | 12 passed on Edge (Windows); 12 passed on Chromium with `CI=true` on Linux |
| Dependency locks | `pip install --require-hashes --dry-run` | runtime lock regenerated with all-platform hashes; both locks verified on Windows and Linux |
| Container | `docker build`, then run with the compose settings | image 642 MB; healthy; real batch in 0.66 s; 189 MiB after a batch; compose `app` service healthy |
| Demo mode | smoke run against the server and the container | rate limit `429` after 60 heavy requests per minute; foreign `Host` refused; MVTec categories not served |
| Held-out evaluation | `python -m tools.evaluate <dataset> <category>` | once per part after thresholds were frozen on validation; reports in `evidence/real/` carry dataset manifest hashes and model file hashes |
| Secrets and personal paths | scan of 147 tracked files, 7 rules, with positive controls | no findings |
| Documentation | `pytest tests/test_docs.py`; Mermaid parsed with mermaid 11 | banned terms, links, anchors and placeholders pass; both diagrams parse |

Coverage, honestly: backend modules are mostly 85 to 100%. The offline command-line tools are not unit tested
(`fit`, `evaluate`, `pipeline`, `fit_backbone`, `experiment`, `audit_dataset`: 0%; `calibrate` and `scoring`: under 45%;
`data.prepare`: about 25%), and the ONNX backbone loader is covered only through real runs. That is below the 90%
target for new code. The tools were checked by running them on the real data.

Not done: a cross-check against anomalib, a manual screen-reader pass, the Caddy and HTTPS path, a real server, field
measurements of load time, and anything on Hugging Face.
