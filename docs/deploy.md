# Deploying the public demo

The public demo is the same app with `DEFECT_MODE=demo`. In that mode it:

- accepts only the host names you list and sets a `Secure` cookie;
- deletes uploaded photos, batches and decisions after 30 minutes or less;
- limits how often one visitor can upload or start a batch, and answers `429` with `Retry-After` before it reads or
  decodes anything;
- stops a batch after 20 seconds of work;
- does not list or run categories fitted on data whose licence forbids commercial use (MVTec AD), and keeps those
  that allow public display with credit (VisA);
- shows a banner on every page that says not to upload confidential images.

The public demo has no hosted instance. The image includes **Inspect photos → Real photo playback**. That path runs
without model mounts. Install the fitted VisA artifacts separately to offer live photo inspection.

## What you need

| Item | Size or cost | Measured how |
| --- | --- | --- |
| Fitted models in `artifacts/` | 432 MB for six parts with all models; about 160 MB for the two VisA parts (PaDiM 41 MB, PatchCore 31 MB, reference under 1 MB each) plus the 11 MB backbone | file sizes, 2026-12-01 |
| Memory | 189 MiB in the container after one batch (peak 200 MiB); a bare server process used about 92 MiB idle and 176 MiB during a batch | container cgroup counters and a Windows process, 2026-12-01 |
| Time per photo | 53 to 63 ms for PaDiM in the server, plus a few hundred ms the first time a category loads. In the evaluation tool the median was 20 to 28 ms for PaDiM and 94 to 106 ms for PatchCore | Ryzen 7 7840HS, CPU only |
| Image | 642 MB, built in about 36 seconds once the base images were cached | Docker 29.1.3 in WSL, 2026-12-01 |
| A Linux server | 2 vCPU and 2 GB RAM is enough for a handful of visitors | the compose file caps the app at 2 CPUs and 2 GB |
| A domain name | one A record pointing at the server | needed for HTTPS |

On 2026-12-01 the image was built and run with Docker 29.1.3 (inside WSL on the development computer) using the same
settings as `compose.yaml`: read-only root filesystem, all capabilities dropped, user ID 1000, state in memory. It
became healthy, listed only the VisA categories, finished a real two-photo batch in 0.66 s, returned `429` after the
60th heavy request in a minute, and answered a foreign `Host` header with `403`. The compose `app` service also started
and passed its health check. **Not run:** Caddy and the HTTPS certificate (they need a public domain and ports 80 and
443), a real server, and anything on Hugging Face.

On 3 December 2026 the image built again from clean source. `docker image ls` reported 645 MB of disk usage and
`docker image inspect` reported about 168 MB for the image. With 2 vCPU, 2 GiB RAM, a read-only root and no
external network, the cold container served playback. A second container with
the verified PCB1 artifacts mounted read-only completed two PaDiM findings and served both heat maps. Cgroup memory
was sampled at about 264 MiB after the cold probe and 190 MiB after the live batch. These are two local observations
and do not measure peak load or hosted capacity.

For live inspection, [fit the models](user-guide.md#fit-a-model-for-live-inspection) or copy a verified `artifacts/`
folder you already have.

## Option A: one Linux server with Docker Compose and Caddy (recommended)

1. Install Docker Engine and the Compose plugin on the server.
2. Point your domain's A record at the server and open ports 80 and 443.
3. Copy the repository to the server, then copy the fitted models next to `compose.yaml`: the `visa-*` folders of
   `artifacts/` and the backbone file (`backbone-resnet18-tv-in1k.onnx` with its `backbone.json`). Optional: copy
   `.local/data/prepared/visa` to the same path on the server if you want VisA sample photos in the demo.
   Do not copy models or photos made from MVTec AD to a public server: its licence forbids commercial use. The demo
   refuses to list or run any category whose licence says non-commercial, as a second line of defence.
4. Start it:

   ```sh
   DOMAIN=bench.example.org docker compose up -d --build
   ```

5. Check it. Both commands should print JSON with `"status":"ready"`. The first asks the container, the second goes
   through Caddy over HTTPS:

   ```sh
   docker compose exec app python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8060/health/ready').read())"
   curl -s https://bench.example.org/health/ready
   ```

Caddy gets and renews the certificate on its own. The app listens only inside the Compose network, and only Caddy's
fixed address (`172.30.0.2`) may tell it a visitor's real IP address. The database lives in memory (`tmpfs`), so a
restart forgets all photos and decisions.

To update: pull the new code and run the same `docker compose up -d --build`.

### Settings

All settings are environment variables on the `app` service. Only `DOMAIN` is required.

| Variable | Default in demo mode | Meaning |
| --- | --- | --- |
| `DEFECT_ALLOWED_HOSTS` | set from `DOMAIN` | host names the app answers to |
| `DEFECT_TTL_MINUTES` | 30 (the most allowed) | how long photos, batches and decisions are kept |
| `DEFECT_REQUESTS_PER_MINUTE` | 60 | per visitor, for uploads and batch starts |
| `DEFECT_MAX_UPLOAD_BYTES` | 6 MiB | largest photo |
| `DEFECT_ITEMS_PER_JOB` | 6 | photos per batch |
| `DEFECT_JOB_SECONDS` | 20 | time limit per batch |
| `DEFECT_MAX_ACTIVE_JOBS` | 2 | batches running or waiting at once |
| `DEFECT_ONNX_THREADS` | 2 | CPU threads per photo |
| `DEFECT_TRUSTED_PROXIES` | Caddy's address | who may set `X-Forwarded-For` |

The server refuses to listen on anything but `127.0.0.1` unless `DEFECT_MODE=demo`, and refuses demo mode without
`DEFECT_ALLOWED_HOSTS`.

### Limits to know about

- Visitors are counted by IP address in the memory of one process. Several visitors behind one office or school
  network share one budget, and a second copy of the container would have its own counters.
- The rate limit protects the app, not the network. It does not stop a large flood of traffic. Put the server behind
  your provider's network filtering if that matters.
- Base images are referenced by tag (`node:22-slim`, `python:3.13-slim`, `caddy:2`), not by digest. Pin digests
  before you rely on the image.
- No spending alert or hard cap exists in this setup. A small fixed-price server limits what it can cost.

## Option B: Hugging Face Spaces (Docker)

Checked against the Hugging Face documentation on 2026-12-01. It has not been tried.

- A Docker Space needs a paid Hugging Face plan to create. The free "CPU Basic" hardware (2 vCPU, 16 GB RAM) costs
  nothing to run, but the documentation says creating a Docker Space requires a paid plan. Check this again before
  you start, because plans change. Free hardware goes to sleep when unused.
- The Space's `README.md` needs `sdk: docker` and `app_port: 8060` in its front matter. The default port is 7860.
- The container runs as user ID 1000, which is what the Dockerfile uses. Disk is not persistent, which suits the demo.
- Set `DEFECT_ALLOWED_HOSTS` to your Space's host name, for example `your-name-bench.hf.space`, as a Space variable.
  HTTPS is provided by Hugging Face, so no Caddy is needed.
- The models must be inside the Space's repository, because there is no volume to mount. Use Git LFS for the
  `artifacts/` files, remove `artifacts` from `.dockerignore` and add a `COPY artifacts ./artifacts` line.
- The app sets `X-Frame-Options: DENY`, so the page shown inside the huggingface.co Space frame will be blank. Open
  the `*.hf.space` address directly.
- Do not set `DEFECT_TRUSTED_PROXIES` here. Without it every visitor is counted under the proxy's address, so the
  per-visitor rate limit becomes one shared limit. Raise `DEFECT_REQUESTS_PER_MINUTE` to compensate.

## Rolling back

Keep the previous image: `docker compose build` tags the new one over the old, so tag before building
(`docker tag quality-bench-app quality-bench-app:previous`). To go back, point the `app` service at the tag and run
`docker compose up -d`. The demo stores nothing that needs migrating back, because its database is rebuilt in memory
on every start.
