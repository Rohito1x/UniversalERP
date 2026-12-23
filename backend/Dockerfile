FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Create non-root runtime user
RUN groupadd --system erp && useradd --system --gid erp --create-home erpuser

FROM base AS builder

ENV PIP_NO_CACHE_DIR=0
COPY pyproject.toml ./
COPY app ./app
RUN --mount=type=cache,target=/root/.cache/pip pip install --no-input --retries 5 --timeout 60 --prefix=/install .

FROM base AS runtime

COPY --from=builder /install /usr/local
COPY --chown=erpuser:erp app ./app
COPY --chown=erpuser:erp migrations ./migrations
COPY --chown=erpuser:erp alembic.ini ./alembic.ini

USER erpuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --retries=5 --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=3).read()"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
