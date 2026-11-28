FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src

WORKDIR /app

RUN groupadd --system medusa \
    && useradd --system --gid medusa --create-home --home-dir /home/medusa medusa

COPY pyproject.toml README.md VERSION.txt INTEGRATION_VERSION.txt INTEGRATION_MANIFEST_RI4.json alembic.ini ./
COPY alembic ./alembic
COPY src ./src
COPY scripts ./scripts
COPY assets ./assets
COPY data/GSE134986/fair ./data/GSE134986/fair
COPY data/GSE134986/metadata ./data/GSE134986/metadata
COPY data/GSE134986/reports ./data/GSE134986/reports
COPY data/GSE134986/published_reference ./data/GSE134986/published_reference
COPY results/v437_external_reference_status.json ./results/v437_external_reference_status.json

RUN pip install --no-cache-dir -e . \
    && mkdir -p /app/var \
    && chown -R medusa:medusa /app

USER medusa

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=3)" || exit 1

CMD ["sh", "-c", "alembic upgrade head && python scripts/bootstrap_local.py --skip-user && exec uvicorn medusa.api.main:app --host 0.0.0.0 --port 8000"]

