FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

ARG INSTALL_WHISPER=true

COPY apps/worker/pyproject.toml /build/pyproject.toml
RUN pip install --upgrade pip "setuptools>=69.0" && \
    python -c "import os, pathlib, subprocess, tomllib; p = tomllib.loads(pathlib.Path('pyproject.toml').read_text('utf-8'))['project']; deps = list(p['dependencies']); deps += p.get('optional-dependencies', {}).get('transcription', []) if os.environ.get('INSTALL_WHISPER', 'true').lower() == 'true' else []; subprocess.check_call(['pip', 'install', '--no-cache-dir', '--prefix=/install', *deps])"

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MEDIA_TEMP_ROOT=/tmp/cia-worker \
    WHISPER_CACHE_DIR=/var/cache/whisper \
    TRANSCRIPTION_DOWNLOAD_ROOT=/var/cache/whisper \
    HF_HOME=/var/cache/whisper

RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg fonts-noto-core fonts-dejavu-core && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --gid 10002 workergroup && \
    useradd --uid 10002 --gid workergroup --shell /usr/sbin/nologin --create-home workeruser && \
    mkdir -p /tmp/cia-worker /var/cache/whisper && \
    chown -R workeruser:workergroup /tmp/cia-worker /var/cache/whisper

WORKDIR /app

COPY --from=builder /install /usr/local
COPY apps/worker/pyproject.toml /app/pyproject.toml
COPY apps/worker/app /app/app

RUN pip install --no-cache-dir --no-build-isolation --no-deps . && \
    chown -R workeruser:workergroup /app

USER workeruser

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, redis; c = redis.from_url(os.environ['REDIS_URL']); c.ping()" || exit 1

CMD ["arq", "app.main.WorkerSettings"]
