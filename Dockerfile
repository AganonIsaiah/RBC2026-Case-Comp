# One image: builds the React app, then serves it and the API from FastAPI on :8000.
FROM node:22-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 POLYBOT_MODE=mock
COPY pyproject.toml uv.lock README.md ./
COPY backend/ backend/
RUN uv sync --frozen --no-dev
COPY data/ data/
COPY fixtures/ fixtures/
COPY --from=web /app/frontend/dist frontend/dist
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "polybot", "serve", "--host", "0.0.0.0", "--port", "8000"]
