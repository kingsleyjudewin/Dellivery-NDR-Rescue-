FROM node:24-slim AS console
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 UV_PYTHON_DOWNLOADS=never
RUN pip install --no-cache-dir uv==0.12.6
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY app app
# The app reads its schema, approved wording and word lists from here.
COPY docs/architecture/schema.sql docs/architecture/replies.yaml docs/architecture/vocabulary.yaml docs/architecture/
COPY --from=console /web/dist web/dist
RUN useradd --no-create-home app
USER app
EXPOSE 10000
# One process: the TMS rate limiter is in memory (07). The proxy headers give the caller's address.
CMD ["sh", "-c", "exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
