# syntax=docker/dockerfile:1
# Modified for the Nova BI demo edition. See NOTICE.
# Образы backend для разработки и запуска стенда.
# Секреты в образ не попадают: ни ARG, ни ENV, ни COPY .env — только окружение при запуске.

# Standalone presentation assets; existing frontend dependencies, no Node in backend runtime.
FROM node:22-bookworm-slim AS diagnostics-ui
RUN npm install -g pnpm@12.4.1
WORKDIR /ui
COPY --from=frontend package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY --from=frontend src ./src
COPY --from=frontend tsconfig.json vite.diagnostics.config.ts ./
RUN pnpm build:diagnostics

FROM scratch AS diagnostics-assets
COPY --from=diagnostics-ui /ui/dist-diagnostics /

FROM python:3.12-slim-bookworm AS base

COPY --from=ghcr.io/astral-sh/uv:0.12.13 /uv /uvx /usr/local/bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:${PATH}"

WORKDIR /app

# --- dev: все зависимости, тесты, линтер; код монтируется в compose.yaml ------------------------
FROM base AS dev

COPY --from=diagnostics-ui /ui/dist-diagnostics /opt/nova-bi/diagnostics

ENV RUFF_CACHE_DIR=/tmp/ruff-cache

# Зависимости ставятся из lock-файла до копирования кода — слой кешируется.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

COPY app ./app
COPY tests ./tests
COPY alembic ./alembic
COPY alembic.ini ./

RUN useradd --create-home --uid 10001 app

# Каталог хранилища создаётся в образе с нужным владельцем: Docker переносит владельца
# каталога в новый named volume при первом монтировании, поэтому backend пишет туда
# без запуска от root.
RUN mkdir -p /var/lib/nova-bi/uploads && chown -R app:app /var/lib/nova-bi

USER app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# --- production: только runtime-зависимости ---------------------------------------------------
FROM base AS production-deps

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

# --- production: только runtime-зависимости, минимизированный рантайм --------------------------
FROM python:3.12-slim-bookworm AS production

COPY --from=diagnostics-ui /ui/dist-diagnostics /opt/nova-bi/diagnostics

# Коммит сборки (compose.yaml передаёт APP_REVISION): резервная копия и выкат определяют по
# этому label фактически работающий код. Без аргумента — "unknown".
ARG APP_REVISION=unknown
LABEL org.opencontainers.image.revision="${APP_REVISION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}"

WORKDIR /app

COPY --from=production-deps /opt/venv /opt/venv
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./

# Байт-код компилируется при сборке: файловая система контейнера только для чтения.
# Удаляем пакетные менеджеры и кэши для защиты от Living-off-the-Land и модификации пакетов
RUN python -m compileall -q app alembic \
    && useradd --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin --uid 10001 app \
    && mkdir -p /var/lib/nova-bi/uploads \
    && chown -R app:app /var/lib/nova-bi \
    && rm -rf /usr/bin/apt* /usr/bin/dpkg* /var/lib/apt /var/lib/dpkg /var/cache/apt

USER app

EXPOSE 8000
# Число процессов задаёт compose.yaml (BACKEND_WORKERS). Proxy-заголовкам не доверяем (D95).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
