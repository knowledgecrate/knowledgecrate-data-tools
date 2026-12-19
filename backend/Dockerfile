# syntax=docker/dockerfile:1
# Pinned base: Python 3.12 on Debian 12 (bookworm).
FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN groupadd -g 10001 kcapp && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin -d /nonexistent kcapp
WORKDIR /app
COPY requirements.txt requirements.lock ./
RUN pip install -r requirements.lock
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

FROM base AS api
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-proxy-headers", "--no-server-header"]

# Isolated processing worker: Debian-based image with document toolchain.
FROM base AS worker
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ghostscript qpdf poppler-utils libarchive13 libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-ben tesseract-ocr-mar tesseract-ocr-tel \
      tesseract-ocr-tam tesseract-ocr-guj tesseract-ocr-urd tesseract-ocr-kan tesseract-ocr-ori tesseract-ocr-mal \
      tesseract-ocr-chi-sim tesseract-ocr-chi-tra tesseract-ocr-spa tesseract-ocr-ara tesseract-ocr-fra \
      tesseract-ocr-por tesseract-ocr-rus \
      libreoffice-core libreoffice-writer libreoffice-calc libreoffice-impress \
      fonts-dejavu-core fonts-liberation2 fonts-noto-core fonts-droid-fallback fonts-nanum \
 && rm -rf /var/lib/apt/lists/*
USER 10001:10001
CMD ["celery", "-A", "app.worker.celery_app:celery", "worker", "-B", "--prefetch-multiplier=1", "-Q", "jobs_priority,jobs", "--loglevel=INFO", "-s", "/var/lib/knowledgecrate/storage/tmp/celerybeat-schedule"]

# Test image = worker toolchain + test deps (processors are tested against real binaries).
FROM worker AS test
USER 0
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY tests ./tests
COPY scripts ./scripts
USER 10001:10001
CMD ["pytest", "-q"]
