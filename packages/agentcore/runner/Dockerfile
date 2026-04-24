FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends curl && \
    rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

# Install shared package from pyproject.toml
COPY shared/ /tmp/shared/
RUN uv pip install --system --no-cache-dir /tmp/shared/ && \
    rm -rf /tmp/shared/

# Install runner dependencies from pyproject.toml (stub __init__.py for hatch)
COPY runner/pyproject.toml /tmp/runner/pyproject.toml
RUN mkdir -p /tmp/runner/geosim_runner && touch /tmp/runner/geosim_runner/__init__.py
RUN uv pip install --system --no-cache-dir /tmp/runner/ && rm -rf /tmp/runner/

# Copy shared module (imported directly)
COPY shared/geosim_shared/ /app/geosim_shared/

# Copy runner package (includes prompts)
COPY runner/geosim_runner/ /app/geosim_runner/

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD curl -f http://localhost:8080/health || exit 1

RUN useradd --create-home appuser
USER appuser

ENV PYTHONUNBUFFERED=1
ENV LOG_LEVEL=INFO

CMD ["python", "-m", "geosim_runner"]
