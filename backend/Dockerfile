FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv

COPY pyproject.toml ./
# quickjs ships wheels for x86-64 Linux only. On arm64 (Docker on Apple silicon)
# pip builds it from source, which the slim image cannot do, so the first attempt
# is the whole install where a wheel exists and the fallback adds a compiler,
# builds, and takes it out again.
RUN (pip install --no-cache-dir -e . \
    || (apt-get update \
        && apt-get install -y --no-install-recommends gcc libc6-dev \
        && pip install --no-cache-dir -e . \
        && apt-get purge -y --auto-remove gcc libc6-dev \
        && rm -rf /var/lib/apt/lists/*)) \
    && pip install --no-cache-dir alembic

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

# A fresh named volume copies this directory's mode, which is the only way to
# get a cache two services running as PUID can both write without a root
# init step.
RUN mkdir -p /reader-cache && chmod 1777 /reader-cache

EXPOSE 8000
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
