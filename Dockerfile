# bondengine: pricing engine, CLI and HTTP API.
#
#   docker build -t bondengine .
#   docker run --rm -p 8000:8000 bondengine            # API on :8000 (docs at /docs)
#   docker run --rm bondengine demo --out /tmp/out     # end-to-end pipeline
#   docker run --rm bondengine verify                  # engine vs 50-digit oracle
#   docker run --rm --entrypoint python bondengine -m pytest -q
#
# Base image pinned to an exact patch release; Python packages pinned in requirements.txt.
FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=180 \
    PIP_RETRIES=10 \
    HOME=/tmp

WORKDIR /app

# Dependencies first: this layer is reused until requirements.txt changes.
COPY requirements.txt .
# `pip check` fails the build if the pinned set is not self-consistent.
RUN pip install -r requirements.txt && pip check

COPY pyproject.toml README.md ./
COPY src ./src
COPY data ./data
COPY tests ./tests

# Unprivileged runtime user; the code and data are read-only to it.
RUN useradd --uid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin bondengine
USER bondengine

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status != 200)"]

ENTRYPOINT ["python", "-m", "bondengine"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
