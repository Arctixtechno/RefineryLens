# RefineryLens REST API
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies first so code edits don't bust the layer cache.
COPY pyproject.toml README.md ./
RUN mkdir -p src/refinerylens && touch src/refinerylens/__init__.py \
    && pip install ".[api]" \
    && pip uninstall -y refinerylens

COPY src ./src
RUN pip install --no-deps . \
    && useradd --create-home --uid 1000 app
USER app

EXPOSE 8000
ENV REFINERYLENS_ENGINE=auto

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4); sys.exit(0)"

CMD ["uvicorn", "refinerylens.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
