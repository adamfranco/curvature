# syntax=docker/dockerfile:1

# A PostgreSQL server with PostGIS and curvature's tables, for
# curvature-output-postgis. Build it from the root of the repository:
#
#   docker build -f docker/postgis/Dockerfile -t curvature-postgis .
#
# or use compose.yaml in this directory.
#
# Built on the official postgres image rather than postgis/postgis, which
# isn't published for arm64 (Apple Silicon).

ARG PG_MAJOR=17
FROM postgres:${PG_MAJOR}-trixie
ARG PG_MAJOR

# The postgres image already has the PostgreSQL project's apt repository,
# which carries PostGIS for each PostgreSQL version.
RUN apt-get update \
    && apt-get install -y --no-install-recommends "postgresql-${PG_MAJOR}-postgis-3" \
    && rm -rf /var/lib/apt/lists/*

# Run in name order the first time the container starts with an empty data
# directory, against $POSTGRES_DB as $POSTGRES_USER.
COPY docker/postgis/10-postgis.sql /docker-entrypoint-initdb.d/
COPY output-master/curvature.sql /docker-entrypoint-initdb.d/20-curvature.sql
