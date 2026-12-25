# Hosted app (cloud/): one image, two processes (web and worker).
# Build from the repository root:
#   docker build -f deploy/cloud/Dockerfile -t egeo-cloud .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
COPY pyproject.toml README.md MANIFEST.in geo_eval.py llm_client.py ./
COPY egeo ./egeo
COPY cloud/requirements.txt ./cloud-requirements.txt
RUN pip install . -r cloud-requirements.txt \
    && rm -rf /build \
    && useradd --system --uid 10001 --home-dir /srv app \
    && mkdir -p /data/backups && chown -R app /data

# The app code; egeo is used from the installed package (its packaged resources).
WORKDIR /srv
COPY cloud ./cloud
USER app
ENV EGEO_CLOUD_HOST=0.0.0.0 \
    EGEO_CLOUD_PORT=8000 \
    EGEO_CLOUD_DB=/data/cloud.sqlite3
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"
CMD ["python", "-m", "cloud", "web"]
