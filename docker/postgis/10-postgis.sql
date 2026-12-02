-- curvature.sql uses PostGIS's geometry type but doesn't create the
-- extension, so create it first.
CREATE EXTENSION IF NOT EXISTS postgis;
