# Next.js apps (apps/web, apps/admin) for the local "all" profile.
# Build from the repo root:
#   docker build -f infra/docker/next-app.Dockerfile \
#     --build-arg APP=@bhojango/web --build-arg APP_DIR=apps/web .
# Node 24 LTS per ADR-011.
# Debian 13 (trixie), as the Python images: its zlib has the minizip fix (security pass).
ARG NODE_IMAGE=node:24-trixie-slim

FROM ${NODE_IMAGE} AS prune
ARG APP
WORKDIR /repo
RUN npm install -g turbo@2.9.4
COPY . .
RUN turbo prune "${APP}" --docker

FROM ${NODE_IMAGE} AS build
ARG APP
ARG APP_DIR
# Rewrites in next.config.mjs are resolved at build time; these point the
# server-side proxy at the core_api container.
ARG CORE_API_URL=http://core-api:8001
ARG REALTIME_URL=http://realtime:8004
# The browser's URLs, baked into the bundle at build time (the defaults are
# local; hosted builds pass the public domains as build variables).
ARG NEXT_PUBLIC_CORE_URL=http://localhost:8001
ARG NEXT_PUBLIC_REALTIME_URL=http://localhost:8004
ARG NEXT_PUBLIC_WORKER_URL=http://localhost:8006
ARG NEXT_PUBLIC_APP_URL=https://bhojango.com
# The website's payment provider (stripe | razorpay; unset = the fake one, refused in production: lib/payments.ts)
ARG NEXT_PUBLIC_PAYMENTS_PROVIDER=
# Sentry error reports from the browser (R19); empty = off (no init, no network)
ARG NEXT_PUBLIC_SENTRY_DSN=
# Only production is indexable by search engines (robots.txt, meta, X-Robots-Tag); the
# headers are fixed at build time, so the environment is a build argument too. turbo.json
# lists APP_ENV in the build's env, or turbo's strict env mode would hide it from `next build`.
ARG APP_ENV=development
ENV NEXT_PUBLIC_CORE_URL=${NEXT_PUBLIC_CORE_URL} \
    NEXT_PUBLIC_REALTIME_URL=${NEXT_PUBLIC_REALTIME_URL} \
    NEXT_PUBLIC_WORKER_URL=${NEXT_PUBLIC_WORKER_URL} \
    NEXT_PUBLIC_APP_URL=${NEXT_PUBLIC_APP_URL} \
    NEXT_PUBLIC_PAYMENTS_PROVIDER=${NEXT_PUBLIC_PAYMENTS_PROVIDER} \
    NEXT_PUBLIC_SENTRY_DSN=${NEXT_PUBLIC_SENTRY_DSN} \
    APP_ENV=${APP_ENV}
ENV USER_SVC_URL=${CORE_API_URL} \
    REALTIME_SVC_URL=${REALTIME_URL} \
    RESTAURANT_SVC_URL=${CORE_API_URL} \
    ORDER_SVC_URL=${CORE_API_URL} \
    PAYMENT_SVC_URL=${CORE_API_URL} \
    NEXT_TELEMETRY_DISABLED=1
WORKDIR /repo
RUN corepack enable
COPY --from=prune /repo/out/json/ .
COPY .npmrc ./
RUN pnpm install --frozen-lockfile
COPY --from=prune /repo/out/full/ .
# config/markets.json is the one copy of where each country lives (packages/ui/sites.js reads it);
# `turbo prune` leaves the repo-root config/ out.
COPY config config
RUN pnpm turbo build --filter="${APP}..."

FROM ${NODE_IMAGE} AS run
ARG APP_DIR
# The same environment at run time as at build time: server-rendered pages read APP_ENV
# when they render (test-site banner, draft banner on legal pages, robots).
ARG APP_ENV=development
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 APP_DIR=${APP_DIR} APP_ENV=${APP_ENV}
WORKDIR /repo
# Security (trivy): Debian security fixes, and no npm at runtime (its bundled
# undici and brace-expansion had HIGH CVEs; next is started directly).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* \
 && rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx
# Security (trivy DS002): run as the image's unprivileged "node" user; it owns the
# app so Next can write its cache (ISR). next is started directly (no pnpm at runtime).
COPY --from=build --chown=node:node /repo .
USER node
EXPOSE 3000
# Idle connections kept 130 s (Node's default is 5 s), longer than the load balancer's 120 s (pilot soak).
CMD ["sh", "-c", "cd \"$APP_DIR\" && exec /repo/node_modules/.bin/next start -p \"${PORT:-3000}\" --keepAliveTimeout 130000"]
