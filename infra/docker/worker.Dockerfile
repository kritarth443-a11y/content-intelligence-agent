FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg fonts-noto-core fonts-dejavu-core && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY apps/worker/pyproject.toml /app/pyproject.toml
RUN pip install --upgrade pip "setuptools>=69.0" && \
    python -c "import pathlib, subprocess, tomllib; p = tomllib.loads(pathlib.Path('pyproject.toml').read_text('utf-8'))['project']; deps = p['dependencies'] + p.get('optional-dependencies', {}).get('dev', []); subprocess.check_call(['pip', 'install', *deps])"

COPY apps/worker/app /app/app
COPY apps/worker/tests /app/tests
RUN pip install --no-build-isolation --no-deps .

CMD ["arq", "app.main.WorkerSettings"]
