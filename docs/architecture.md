# Visual Quality & Defect Inspection architecture

**November 28, 2026.** CV-06 is a local decision aid for synthetic four-pocket trays. It supplies candidate decisions, regions and evidence. The reviewer records the final disposition.

[Requirements](../../../portfolio_cv_backend_plan/projects/CV-06_DEFECT.md) · [CV rules](../../../portfolio_cv_backend_plan/02_CV_AGENT_EXTENSION.md) · [Assignment](../../Handoffs/CV-06_DEFECT_PROMPT.md) · [Run locally](../README.md)

## Contents

[Starting point](#1-starting-point) · [Processing](#2-processing-and-ownership) · [Data](#3-dataset-and-annotation) · [Models](#4-model-card-and-thresholds) · [Evaluation](#5-held-out-case-study) · [Contracts](#6-api-and-storage-contracts) · [Boundaries](#7-boundaries-and-operations) · [Design](#8-workspace-and-accessibility) · [Checks](#9-milestones-and-owner-checks)

## 1. Starting point

The starter returned HTTP 200 and `{"project":"CV-06","status":"ok"}` from port 8060 before edits. Git began on unborn local `main` without a remote.

## 2. Processing and ownership

```mermaid
flowchart LR
    A["Synthetic PNG and manifest"] --> B["Bounded decode and alignment"]
    B --> C["Regional residuals"]
    C --> D["Reference or logistic score"]
    D --> E["Candidate, region and heatmap"]
    E --> F["SQLite finding"]
    F --> G["React reviewer workspace"]
    G --> H["Versioned human disposition"]
    A --> J["Offline training and validation"]
    J --> K["Frozen numerical artifact"]
    K --> D
    K --> L["Offline held-out report"]
    L --> G
```

| Owner | Responsibility |
| --- | --- |
| [fixtures](../backend/inspection/fixtures.py) | Dataset, rights, manifest, hashes and bounded decode |
| [vision](../backend/inspection/vision.py), [models](../backend/inspection/models.py), [metrics](../backend/inspection/metrics.py) | Affine alignment, residuals, adapters, thresholds and outcome math |
| [store](../backend/inspection/store.py), [schema](../backend/inspection/schema.sql), [worker](../backend/inspection/worker.py) | Durable jobs, findings and append-only reviewer history |
| [app](../backend/app.py), [routes](../backend/inspection/routes.py), [boundary](../backend/inspection/boundary.py) | Loopback HTTP, owner session, admission and lifecycle |
| [experiment](../tools/experiment.py) | Offline generation, fit, validation and evaluation |
| [web](../web), [content](../public/defect-inspection.model.json) | Responsive inspector, dataset and evaluation views with bundled English copy |

**ADR 1 · Vision.** Use OpenCV affine warping and NumPy residuals. Fixed landmark geometry supports explainable pockets. Compare a nine-feature NumPy logistic model with the template. A learned normal-only detector would avoid needing defect labels and would still need a representative catalog of acceptable variation. Training locally avoids pretrained weight licensing, network inference and a separate tensor runtime.

**ADR 2 · Jobs.** A single local worker with a durable SQLite WAL queue keeps admission, attempts and results in one transaction boundary. A broker would add a second durable store. Keep native decode outside database writes.

**ADR 3 · Web.** Build React with Vite and serve the bundle and API from FastAPI on one origin. The same-origin workspace can display saved jobs and upload no media. Native applications and hosted deployment are outside this profile.

## 3. Dataset and annotation

| Split | Batches | Items | Views | Acceptable / missing / damage |
| --- | --- | ---: | ---: | --- |
| Train | B01–B04 | 48 | 96 | 64 / 16 / 16 |
| Validation | B05–B06 | 24 | 48 | 32 / 8 / 8 |
| Held-out | B07–B08 | 24 | 48 | 32 / 8 / 8 |

Seed 6081 generates two separately transformed views per item. Every batch belongs to exactly one split. Items have separate identities, mildly varied finishes and etched serials. The integrity test checks disjointness and all 192 encoded hashes and decodes. The family has intentionally similar geometry, and all partitions share the same synthetic renderer. The manifest at `.local/fixtures-v1/manifest.json` has SHA-256 `02fe7cf899244ea76b80a77ad1e50044446053e49c80aed4589d3e1deb998988`.

The coarse appearance audit (`python -m tools.audit_dataset`) found 467/4,320 near pairs across test/train and 129/2,160 across test/validation. The cutoff was two mean grayscale levels after alignment, median correction and downsampling. It excluded the three views that could not be aligned. These similarities reflect common tray geometry and the shared generator. They are a source of optimism in the measured results even though all physical identities and batches are disjoint.

Original procedural data permits local inspection, training and evaluation. It contains trays only. Capture consent, people and third-party image assets are absent. Simulated variations include cosmetic finishes, illumination, pose, glare, blur and obscured landmarks.

Label intact pockets and permitted cosmetic markings acceptable. Box the empty seat for a missing insert and the damaged pixels for a scratch. Use a separate ROI label to describe an area to inspect. Fixture truth boxes are in aligned 320 × 224 coordinates. Manual annotation boxes use source-photo pixels and upper-left origin with positive size. Manual entries preserve history in SQLite and leave evaluation truth and training artifacts intact.

## 4. Model card and thresholds

Three orange landmarks establish the affine transform. Check the fourth within 2 pixels and refuse implausible scale or missing landmarks as review required. Convert to grayscale, compensate global brightness using the unmarked carrier patch and flag changes of at least 21/255. The reference score is the largest fraction of changed pixels among the four pockets. The heatmap marks the top pocket and its largest changed component.

The supervised model fits class-weighted, L2-regularized logistic regression on nine features including signed and absolute residuals, edge differences and component area. It uses 384 training regions with 32 positive examples, 650 full-batch steps and .025 weight regularization. The maximum regional score ranks anomalies. It has no defect-probability calibration. The heatmap gives input differences for both adapters. The model artifacts and reports contain numerical JSON only. The model loader bounds length and validates version, feature order, finite numbers, positive scales and dataset hash. Frozen model SHA-256 is `4d235f9667446d904432b04b95d707e458722bdd6f7bb1164ec3aa18867b6c2a`.

**Initial baseline.** With exploratory cutoffs .075 and .10, acceptable `B05-P01-V1` scored .2113 in SW and the missing-part `B05-P02-V1` scored .7412 in SE. Both were defect candidates. This produced 0/1 false accepts, 1/1 false rejects and 0/2 review. The missing part's changed box was `174, 121, 75, 42`.

**Validation.** The sweep used only B05–B06. Score below low means pass candidate, score at or above high means defect candidate and the band means review required. Failure to align requires review regardless of boundaries. The selected threshold pairs minimize illustrative per-view cost 6 × false accept + 3 × false reject + 1 × review. A lower-review policy uses 6/3/4. The review-first policy uses 12/8/1 and returned the selected pair for both models.

| Model and validation policy | Low / high | FA / 16 | FR / 32 | Review / 48 |
| --- | --- | ---: | ---: | ---: |
| Reference, selected | .1353 / .5947 | 0 | 0 | 28 |
| Logistic, selected | .3499 / .9254 | 0 | 0 | 17 |
| Reference, lower review | See explorer | 3 | 10 | 0 |
| Logistic, lower review | See explorer | 0 | 10 | 0 |
| Reference, illustrative single cutoff | .15 / .15 | 0 | 20 | 0 |
| Logistic, illustrative single cutoff | .15 / .15 | 0 | 30 | 0 |

## 5. Held-out case study

Run on November 27 at 11:29 p.m. America/Chicago (November 28 UTC). B07 and B08 were scored with thresholds frozen before evaluation. The CLI checks source hashes against the calibration artifact.

| Model | False accepts | False rejects | Review required | Precision | Recall | Warm p50 / p95 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Reference | 0/16 (0%) | 10/32 (31.25%) | 20/48 (41.67%) | 7/17 | 7/16 | 5.54 / 6.43 ms |
| Logistic | 1/16 (6.25%) | 10/32 (31.25%) | 10/48 (20.83%) | 8/18 | 8/16 | 5.74 / 9.99 ms |

| Batch | Reference FA / FR / review | Logistic FA / FR / review |
| --- | --- | --- |
| B07 glare and ordinary finish | 0/8 · 0/16 · 15/24 | 1/8 · 0/16 · 5/24 |
| B08 shifted cosmetic pattern and ordinary finish | 0/8 · 10/16 · 5/24 | 0/8 · 10/16 · 5/24 |

A false accept is a pass candidate on a defective view. A false reject is a defect candidate on an acceptable view. Views sent to review remain in the truth denominators, including three unusable views per model. At object level the highest escalation across views wins, in order defect, review, pass. Both adapters had 0/8 object-level false accepts and 5/16 false rejects. Reference sent 10/24 objects to review and logistic sent 6/24.

**Localization.** Box IoU uses all 16 labeled defective views with zero assigned to absent proposals. Reference mean was .438 including misses and .500 over 14 proposed boxes. Logistic was .491 including misses and .604 over 13 proposed boxes. IoU ≥ .50 occurred 7 and 8 times respectively. Pockets and connected components can highlight glare or registration edges rather than the damage.

**Failures.** `B07-P10-V2` scored .324 on a subtle scratch, below .3499. Its other view entered review. `B08-P01-V1` has shifted cosmetic finish flagged by both models. `B07-P04-V2` and `B07-P07-V2` have obstructed landmarks. Blur forced review on `B08-P08-V2`. The [report](../evidence/evaluation-v1.json) and failure gallery include truth labels, class confusion, scores and conditions.

**Performance.** Windows, Ryzen 7 7840HS, Python 3.13.15, NumPy 2.2.6 and OpenCV 4.12.0, one OpenCV thread. Timings include PNG read, hash, decode, alignment, features and prediction. First observed view took 14.95 ms on reference and 4.99 ms on logistic after shared code had warmed. Remaining 47 views ran at 186 and 160 views/s respectively. Evaluation peak working set was 48.0 MiB and process CPU was 93.3% of one core. The demo budget is warmed inference p95 under 50 ms and a cooperative 20-second worker deadline. App worker per-view records also include PNG encoding. API/network latency, process-cold logistic, field Web Vitals and GPU remain unmeasured.

## 6. API and storage contracts

All resource routes use `/api/v1`. Errors carry a stable `code`, with validation field paths where applicable.

| Route | Contract |
| --- | --- |
| `POST /session` | Issue or reuse an opaque HttpOnly cookie |
| `GET /dataset`, `GET /dataset/{assetId}/photo` | Catalog and verified PNG |
| `GET/POST /dataset/{assetId}/annotations` | List or append using expected version, label, box and note |
| `GET /inspections` | Up to 30 recent owner batches |
| `POST /inspections` | Accept 1–24 unique catalog asset IDs, model version and request key. Return 202 and job location. Key replay returns matching job. |
| `GET /inspections/{id}` | Status, attempt, artifact, findings, thresholds and review histories |
| `POST /inspections/{id}/cancel`, `POST /inspections/{id}/retry` | Use expected attempt. The retry preserves completed findings and uses the same model artifact. |
| `PATCH /inspections/{id}/review` | Asset ID, expected version, disposition and reason. Stale writes return 409. |
| `GET /inspections/{id}/findings/{assetId}/{kind}` | Saved aligned or overlay PNG |
| `GET /models/{version}/evaluation` | Dated model, validation and held-out evidence |

An atomic write checks the job's running state and attempt before inserting each unique job/asset result. The last finding and completion commit together. Cancel fences the current attempt and lets a bounded image call return. Retry advances the attempt and skips stored findings. A process lock excludes simultaneous workers on the same database. Startup marks interrupted running jobs failed. The original candidate persists alongside separately appended reviewer events and their UTC timestamps. SQLite migration identity is `user_version=1`.

## 7. Boundaries and operations

- The service binds to 127.0.0.1 and validates Host, Origin and Fetch Metadata. A random browser token scopes jobs, findings, reviews and annotations by its hash. Synthetic catalog and evaluation are shared. Use one consistent hostname. The browser cookie expires after 30 days. This profile runs with same-origin CSP and loopback HTTP.
- JSON streams cap at 8 KiB and four seconds. Catalog PNGs cap at 256 KiB, exact dimensions and manifest digest before native decode. Admission caps 4 active jobs, 24 views per job, 5 attempts per job and 200 total jobs. Reviews cap at 20 per finding. Annotations cap at 30 per asset per owner and 6,000 globally. The Uvicorn command limits concurrent work.
- One SQLite profile retains saved work until the owner archives or removes it with the service stopped. Preserve SQLite sidecars or use SQLite backup. The app has no automated restore/export. Clearing the cookie can make its saved work inaccessible through the workspace. Test databases remain separate under `.local/test-runs/`.
- Original fixtures and weights need no third-party media or model license. Python dependencies include their notices in the locked wheels. OpenCV wheels also have bundled-native notices. React/React DOM and Vite use MIT. TypeScript and Playwright use Apache-2.0. Axe packages include their notices. The owner chooses repository distribution terms. External hosting, TLS accounts, live capture, native packaging and paid infrastructure are outside this delivery.

## 8. Workspace and accessibility

A light inspection table surrounds dark image wells. A gallery-first design would give larger previews at the cost of separating the measured evidence and the disposition form. Desktop puts evidence and scores side by side. Narrow layouts stack them. Statuses have text and distinct shapes, and all heatmaps have text alternatives and coordinates. Annotation and threshold exploration use native form controls.

References reviewed November 27, 2026. CVAT informed per-image history and keyboard alternatives, Cognex informed image quality checks, and LandingLens informed the source/result gallery. These are workflow references. [CVAT](https://docs.cvat.ai/docs/annotation/annotation-editor/objects-sidebar/) · [Cognex](https://docs.cognex.com/vidi_413/web/EN/vidisuite/Content/ViDi-Topics/overview/images.htm?TocPath=Cognex+ViDi+Tools+and+Concepts%7CImages%7C_____0) · [LandingLens](https://landing.ai/wp-content/uploads/2020/10/LandingAI-FeatureGuide-41001-02-EN.pdf) · [OpenCV 4.12](https://docs.opencv.org/4.12.0/d4/d61/tutorial_warp_affine.html)

## 9. Milestones and owner checks

| Milestone | Implementation and evidence | Owner exercise |
| --- | --- | --- |
| M0 · Dataset | Procedural fixtures, disjoint split, image hashes | Explain how randomly splitting the views of a tray biases the test. |
| M1 · Reference | Landmark alignment, golden scores and region boxes | Estimate what happens to the two initial cases if the upper cutoff is .25. |
| M2 · Comparison | Supervised model, validation-only calibration and model hash | Change the review cost on a copy and explain why thresholds converge. |
| M3 · Review | SQLite queue, localized evidence and versioned disposition | Trace a cancelled view through retry and identify the stale write the store rejects. |
| M4 · Evaluation | Frozen thresholds, per-batch errors, IoU and CPU latency | Explain how 1/16 view-level false accepts can coexist with 0/8 object-level false accepts. |
| M5 · Case study | README demo, model card and in-app failure gallery | Narrate both demo cases, then explain one held-out error using the coordinates and score. |

Teach-backs, owner acceptance, narrated walkthrough, manual screen reader, touch hardware, real production images and real inspection tolerances remain open.

### Local evidence · November 28, 2026

- `GET /health/live`, `GET /health/ready` and the workspace root returned 200 on port 8060. A real two-view API batch completed and labeled the patterned view review required and the missing insert defect candidate. The worker observed 23.52 ms and 15.68 ms including evidence encoding in that two-view run.
- `python -m unittest discover -s tests -v` passed 12 tests. Forced cancellation after one write, duplicate retries, stale attempt rejection, resume without duplicate findings, review conflict and restart recovery were checked on isolated SQLite.
- `npm.cmd run build` and `npm.cmd run test:e2e` passed. The five Playwright cases ran on Edge 158.0.4370.45. They covered the batch, versioned review across reload, annotation, evaluation, 320-pixel reflow, keyboard skip navigation, axe scans and HTTP owner/limit checks. The primary browser journey reported no console errors or requests to external origins. The [captured workspace](evidence/workspace.png) shows the missing insert and the saved reviewer state.
- `npm.cmd ci --offline` completed from the lock. `npm.cmd audit` returned zero advisories for the npm tree. `python -m pip check` passed. A focused source secret scan reported zero matches and detected its synthetic positive control. The repo has no Git history. Full Python/native advisory coverage, coverage percentages, automated Mermaid parsing and hosted CI were outside this check.
- The reproduction command matched the frozen numerical artifact byte for byte and reproduced all held-out decision counts. Timings varied across runs. Measurements above are from the report bundled in the workspace.

**Workspace ledger handoff · November 28, 2026.** CV-06 M0–M5 implemented and ready for local owner review. The baseline made 0/16 false accepts and 10/32 false rejects with 20/48 views routed to review. Logistic reduced review workload to 10/48 and missed one scratch view. Tests covered evidence and owner-scoped overrides in the browser, deliberate cancellation/retry overlap and exact split/model reproducibility. Next owner action is to run the README walkthrough and complete the teach-backs. The checkout remains on unborn local main without a remote.
