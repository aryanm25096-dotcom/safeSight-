FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HUB_DISABLE_XET=1 \
    UV_LINK_MODE=copy

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv

WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE_NOTES.md config.yaml ./
COPY src ./src
COPY scripts ./scripts

RUN uv pip install --system --no-cache \
    torch torchvision \
    --index-url https://download.pytorch.org/whl/cpu \
    && uv pip install --system --no-cache . \
    && python scripts/prefetch_models.py

ENV PORT=8000
EXPOSE 8000

CMD ["sh", "-c", "python scripts/run_server.py --host 0.0.0.0 --port ${PORT:-8000}"]
