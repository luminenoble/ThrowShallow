# 后端镜像：uv 装依赖 → 迁移 + 种子 → uvicorn。构建上下文为仓库根。
FROM python:3.12-slim

ARG UV_DEFAULT_INDEX=https://pypi.org/simple
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/apps/api \
    UV_DEFAULT_INDEX=${UV_DEFAULT_INDEX} \
    UV_HTTP_TIMEOUT=300 \
    PATH="/app/.venv/bin:$PATH"

RUN pip install --no-cache-dir uv

WORKDIR /app
COPY pyproject.toml uv.lock ./

# Export exact package versions from uv.lock, then resolve the corresponding
# wheels through the selected index. This keeps the frozen versions while
# avoiding lockfile artifact URLs that may be unreachable on some networks.
RUN uv export --frozen --no-dev --no-hashes --no-emit-project \
        --output-file /tmp/requirements.lock \
    && uv venv .venv \
    && uv pip sync --python .venv/bin/python \
        --default-index "${UV_DEFAULT_INDEX}" \
        /tmp/requirements.lock

COPY apps/api ./apps/api
COPY fixtures ./fixtures
COPY scripts ./scripts

EXPOSE 8000
CMD ["sh", "-c", "alembic -c apps/api/alembic.ini upgrade head && python scripts/seed_demo.py && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
