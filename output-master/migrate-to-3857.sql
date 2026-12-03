-- Moves curvature_segments.geom from SRID 900913 to web Mercator, 3857, for
-- databases created before curvature.sql declared it. Run it once, as the
-- table's owner, with nothing loading at the time:
--
--   psql -v ON_ERROR_STOP=1 -f output-master/migrate-to-3857.sql
--
-- Afterwards, point anything that queries geom in 900913, such as a tile
-- server's SRID setting, at 3857 instead.
--
-- curvature-output-postgis used to store ST_Transform(geom, 900913). Older
-- PostGIS and PROJ versions defined 900913 as web Mercator, so those rows
-- are already web Mercator and only need relabelling. Current ones transform
-- to it through its own spherical datum instead: each point's geocentric
-- latitude on the WGS84 ellipsoid is projected as if it were a latitude on
-- the sphere, which moves roads about 0.19° south at mid latitudes. Rows
-- loaded that way are converted exactly, by turning that geocentric latitude
-- back into the geodetic one (tan φ = tan φc / (1 - e²)) and projecting it
-- again; longitude is unchanged. Transforming them to 4326 and back with
-- 900913 would leave up to 0.0004° of error.
--
-- Needs PostGIS 3.4 or later, for ST_TransformPipeline.
--
-- A row's shift is found by comparing its geometry, read as web Mercator,
-- with the latitudes the loader also stored in degrees for each of its ways
-- (segment_ways.min_lat, 0.001° below the way's southernmost point). Rows
-- with no ways to compare against are left as they are.
--
-- The table is locked while it is rewritten, so queries wait until the end.

BEGIN;

CREATE TEMPORARY TABLE migrate_3857_check ON COMMIT DROP AS
SELECT s.id,
       -- Latitude error of the row as stored, and as it would be converted.
       abs(degrees(atan(sinh(ST_YMin(s.geom) / 6378137))) - w.lat) AS stored_error,
       abs(degrees(atan(sinh(ST_YMin(s.geom) / 6378137) / (1 - 0.00669437999014))) - w.lat) AS converted_error
FROM public.curvature_segments s
JOIN (SELECT fk_segment, min(min_lat) + 0.001 AS lat FROM public.segment_ways GROUP BY fk_segment) w
  ON w.fk_segment = s.id
WHERE ST_SRID(s.geom) = 900913;

SELECT count(*) FILTER (WHERE converted_error < stored_error - 0.0001) AS shifted_rows_to_convert,
       count(*) FILTER (WHERE NOT converted_error < stored_error - 0.0001) AS rows_to_relabel,
       (SELECT count(*) FROM public.curvature_segments s
        WHERE ST_SRID(s.geom) = 900913
          AND NOT EXISTS (SELECT 1 FROM migrate_3857_check c WHERE c.id = s.id)) AS rows_without_ways
FROM migrate_3857_check;

UPDATE public.curvature_segments s
SET geom = ST_TransformPipeline(s.geom,
  '+proj=pipeline +step +inv +proj=merc +R=6378137 '
  '+step +inv +proj=geoc +ellps=WGS84 +step +proj=merc +R=6378137', 900913)
FROM migrate_3857_check c
WHERE c.id = s.id AND c.converted_error < c.stored_error - 0.0001;

ALTER TABLE public.curvature_segments
  ALTER COLUMN geom TYPE geometry(LineString, 3857) USING ST_SetSRID(geom, 3857);

COMMIT;
