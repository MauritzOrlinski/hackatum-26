# One container: FastAPI serves the API (/api/*) and the built frontend (/).
# The DuckDB file is baked in as read-only data, so compute the indicators
# locally first:  uv run pipeline compute ...   then build this image.
#
#   docker build -t waterpoint . && docker run -p 8000:8000 waterpoint

FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --frozen --no-dev
# Fetch DuckDB's spatial extension at build time so start-up needs no network.
RUN uv run --no-sync python -c "import duckdb; duckdb.connect().execute('INSTALL spatial')"

COPY data/app.duckdb /app/data/app.duckdb
COPY --from=frontend /frontend/build/client /app/frontend/build/client

ENV DATA_DIR=/app/data FRONTEND_DIST=/app/frontend/build/client PORT=8000
EXPOSE 8000
# Hosts such as Render and Cloud Run pass the port to listen on as $PORT.
CMD ["sh", "-c", "uv run --no-sync uvicorn waterpoint.api.main:app --host 0.0.0.0 --port $PORT"]
