# syntax=docker/dockerfile:1

# ==========================================================================
# Builder — resolves the uv-managed venv from uv.lock. No requirements.txt
# needed: `uv sync --frozen` installs exactly what's pinned in the lockfile.
# ==========================================================================
# Base images are pinned by digest so a new upstream push cannot silently
# invalidate the dependency layers below; Dependabot proposes updates weekly.
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim@sha256:531f855bda2c73cd6ef67d56b733b357cea384185b3022bd09f05e002cd144ca AS builder

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

# Dependencies first, separately from app code, so this (slow) layer is
# cached across code-only changes.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ==========================================================================
# Runtime — slim, no uv/build toolchain in the final image.
# ==========================================================================
FROM python:3.13-slim-bookworm@sha256:b4409e44a3e971621ee4bc2f3dc7a53859980685d261ab7a3a7bd4f0b84445c7 AS runtime

# libgl1 / libglib2.0-0: opencv-python (a transitive dependency of rapidocr,
# used for server-side OCR) fails to import without them on Debian slim.
# libpango*, libharfbuzz-subset0: WeasyPrint, which renders invoice PDFs.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 \
        libglib2.0-0 \
        libharfbuzz-subset0 \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system app && useradd --system --gid app --home-dir /app app \
    && mkdir -p /var/lib/lpg/uploads && chown app:app /var/lib/lpg/uploads

WORKDIR /app
COPY --from=builder --chown=app:app /app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    LPG_STORAGE_LOCAL_DIR=/var/lib/lpg/uploads

USER app

# Bake the RapidOCR model weights into the image (runtime stage: needs the
# libgl1/libglib2.0 above). Otherwise they download on the first KYC scan,
# which fails (500) whenever the server cannot reach the model host, and
# re-downloads after every redeploy.
RUN python -c "from lpg.infrastructure.ocr.rapidocr_adapter import _build_engine; _build_engine()"
EXPOSE 8000

CMD ["gunicorn", "lpg.api.app:app", "--config", "gunicorn.conf.py"]
