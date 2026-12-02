# Visual Quality & Defect Inspection

CV-06 is a local review bench for synthetic four-pocket trays. Inspect a batch, compare an aligned photo with the residual heatmap, and record a reviewer disposition with a reason.

![Specimen, aligned heatmap and reviewer disposition](docs/evidence/workspace.png)

## Run locally

From this repository in Windows PowerShell, with Python 3.13 x64 and Node 22.12+ installed:

```powershell
py -3.13 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install --require-hashes -r backend/requirements.lock.txt
& $py -m tools.experiment generate
npm.cmd ci
npm.cmd run build
& $py -m uvicorn backend.app:app --host 127.0.0.1 --port 8060 --limit-concurrency 32 --timeout-keep-alive 5
```

Open **http://127.0.0.1:8060/**. Stop the server with Ctrl+C. Verify the project in a second terminal.

```powershell
Invoke-RestMethod http://127.0.0.1:8060/health/live
Invoke-RestMethod http://127.0.0.1:8060/health/ready
```

## Batch-to-review walkthrough

1. Leave **Reference difference** and the two preselected views in place. Choose **Run inspection**.
2. Select `B05-P01-V1`. The acceptable pattern produces a southwest residual and the frozen policy sends it to review.
3. Select `B05-P02-V1`. The missing southeast insert crosses the defect cutoff. Expand **Regional evidence** for the coordinates and scores.
4. Save a reviewer disposition and reason. Save a second disposition, expand **Review history**, then reload to confirm both versions.
5. In **Dataset**, filter to validation, open a photo, enter a source-pixel rectangle and save a note. Select up to 24 views and choose **Use selection** to make a new batch.
6. In **Evaluation**, compare models and validation policies. Select the regional logistic model and open `B07-P10-V2` in **Failure examples** to see the missed scratch.
7. For a longer batch, use **Cancel batch** while active, then **Retry unfinished views**. The cancellation test forces this overlap so the result is independent of CPU speed.

## Reproduce and verify

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m tools.audit_dataset
& $py -m tools.experiment baseline
& $py -m tools.experiment train --model .local/reproduced-model.json
(Get-FileHash evidence/synthetic/model-v1.json).Hash -eq (Get-FileHash .local/reproduced-model.json).Hash
$cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name).Trim()
& $py -m tools.experiment evaluate --model .local/reproduced-model.json --report .local/reproduced-evaluation.json --cpu $cpu
& $py -m pip check
& $py -m pytest
npm.cmd run build
npm.cmd run test:e2e
```

The browser suite uses installed Microsoft Edge and starts its own server on port 18060 with an isolated SQLite database. The [model](evidence/synthetic/model-v1.json) and [evaluation](evidence/synthetic/evaluation-v1.json) included in the repository power the local app.

## Results and limits

On 48 held-out views, reference difference had **0/16 false accepts**, **10/32 false rejects** and **20/48 review required**. Regional logistic had **1/16**, **10/32** and **10/48**, respectively. The false accept was a subtle scratch. The other view of that item went to review. Both models were sensitive to a shifted cosmetic finish.

The fixtures and weights are original and generated locally. The app uses fixed tray geometry and loopback. Photos, jobs, annotations and review records stay on the machine in `.local/`. The local browser cookie scopes saved work. Final disposition belongs to the reviewer. See the [architecture, source and dependency notices, model card and review checkpoints](docs/architecture.md).
