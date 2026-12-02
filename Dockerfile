# Quality Bench public demo image. Build from the repository root:  docker build -t quality-bench .
# Fitted models are not part of the image. Mount them at /app/artifacts (see docs/deploy.md).

# Stage 1: build the web app.
FROM node:22-slim AS web
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html tsconfig.json ./
COPY public ./public
COPY web ./web
RUN npx vite build

# Stage 2: a slim Python runtime with only the packages the server needs (no PyTorch).
FROM python:3.13-slim AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.lock.txt backend/requirements.lock.txt
RUN python -m pip install --require-hashes -r backend/requirements.lock.txt
RUN useradd --system --uid 1000 --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /state /app/.local && chown app:app /state /app/.local
COPY backend ./backend
COPY tools ./tools
COPY evidence ./evidence
COPY public ./public
COPY --from=web /build/dist ./dist
# The synthetic tray photos are generated, not stored. They are the same bytes on every build.
RUN python -m tools.experiment generate && chown -R app:app /app/.local

USER app
ENV DEFECT_MODE=demo DEFECT_HOST=0.0.0.0 DEFECT_PORT=8060 DEFECT_STATE_DIR=/state
EXPOSE 8060
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8060/health/ready', timeout=4)"]
CMD ["python", "-m", "backend.serve"]
