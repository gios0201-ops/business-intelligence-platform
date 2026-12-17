# syntax=docker/dockerfile:1
# Modified for the Nova BI demo edition. See NOTICE.
# Статическая сборка интерфейса и изолированный локальный сервер.

FROM node:22-bookworm-slim AS deps


RUN npm install -g pnpm@12.4.1

WORKDIR /app
RUN chown node:node /app
USER node

COPY --chown=node:node package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

# --- dev: Vite dev server -----------------------------------------------------------------------
FROM deps AS dev

COPY --chown=node:node . .

EXPOSE 5173
CMD ["pnpm", "dev"]

# --- build: проверка типов и production-сборка ------------------------------------------------
FROM deps AS build

COPY --chown=node:node . .
ARG VITE_DEMO_MODE=false
ENV VITE_DEMO_MODE=$VITE_DEMO_MODE
RUN pnpm build

FROM nginx:1.30-alpine AS production
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
