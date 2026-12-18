FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY apps/api/pyproject.toml /app/pyproject.toml
RUN pip install --upgrade pip "setuptools>=69.0" && \
    python -c "import pathlib, subprocess, tomllib; p = tomllib.loads(pathlib.Path('pyproject.toml').read_text('utf-8'))['project']; deps = p['dependencies'] + p.get('optional-dependencies', {}).get('dev', []); subprocess.check_call(['pip', 'install', *deps])"

COPY apps/api/alembic.ini /app/alembic.ini
COPY apps/api/alembic /app/alembic
COPY apps/api/app /app/app
COPY apps/api/tests /app/tests
RUN pip install --no-build-isolation --no-deps .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
