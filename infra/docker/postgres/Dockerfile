# PostgreSQL 16 + PostGIS 3 for the AWS servers (infra/modules/server), built for linux/arm64 and linux/amd64.
# postgis/postgis publishes amd64 only, and the servers are Graviton (arm64). The extensions the migrations create
# (postgis, pg_trgm, uuid-ossp: backend/migrations/versions/0003_extensions.py) come from Debian's PGDG packages.
FROM postgres:16-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-16-postgis-3 \
 && rm -rf /var/lib/apt/lists/*
