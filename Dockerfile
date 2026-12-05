# One-container deploy (Hugging Face Spaces, or any Docker host): the API on /api/v1 and the web app on /.
# Local development uses docker-compose.yml instead.

# ---- web app (live mode, same origin as the API) -------------------------------------------------------------
FROM node:22-slim AS web
RUN corepack enable
WORKDIR /src/web
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web ./
COPY fixtures /src/fixtures
ENV VITE_API_MODE=live VITE_API_URL=""
RUN pnpm exec vite build --outDir /out

# ---- API ------------------------------------------------------------------------------------------------------
FROM python:3.11-slim
# LightGBM needs the OpenMP runtime, which the slim image does not include
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
RUN useradd -m -u 1000 app
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/src ./src
COPY specs /app/specs
COPY docs/results /app/docs/results
COPY scripts/warm_cache.py /app/scripts/warm_cache.py
RUN uv sync --frozen --no-dev
ENV CAUSALTWIN_SPECS_DIR=/app/specs CAUSALTWIN_RESULTS_DIR=/app/docs/results \
    CAUSALTWIN_CACHE_DIR=/app/backend/.cache CAUSALTWIN_STORE_DIR=/app/backend/.store \
    CAUSALTWIN_WEB_DIR=/app/web CAUSALTWIN_ALLOWED_ORIGINS="*"
# learn every demo scenario's graph now, so visitors do not wait for it
RUN .venv/bin/python /app/scripts/warm_cache.py
COPY --from=web /out /app/web
RUN mkdir -p /app/backend/.store && chown -R app:app /app/backend/.cache /app/backend/.store
USER app
ENV PORT=7860
EXPOSE 7860
CMD ["sh", "-c", "exec .venv/bin/uvicorn causaltwin.api.main:app --host 0.0.0.0 --port ${PORT}"]
