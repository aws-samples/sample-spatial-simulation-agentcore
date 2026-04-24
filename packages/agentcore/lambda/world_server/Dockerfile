FROM public.ecr.aws/lambda/python:3.12

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

# Install shared package from pyproject.toml
COPY shared/ /tmp/shared/
RUN uv pip install --system --no-cache-dir /tmp/shared/ && rm -rf /tmp/shared/

# Install world-server dependencies from pyproject.toml (stub __init__.py for hatch)
COPY lambda/world_server/pyproject.toml /tmp/world_server/pyproject.toml
RUN mkdir -p /tmp/world_server/world_server && touch /tmp/world_server/world_server/__init__.py
RUN uv pip install --system --no-cache-dir /tmp/world_server/ && rm -rf /tmp/world_server/

# Copy shared module into task root (imported directly, not via site-packages)
COPY shared/geosim_shared/ ${LAMBDA_TASK_ROOT}/geosim_shared/

# Copy application code
COPY lambda/world_server/world_server/ ${LAMBDA_TASK_ROOT}/world_server/

CMD ["world_server.handler.lambda_handler"]
