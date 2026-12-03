"""Tests of bin/curvature-output-postgis against a real PostGIS database.

These are skipped unless CURVATURE_TEST_POSTGIS holds a libpq connection
string for a database with curvature's tables, such as the one that
docker/postgis/compose.yaml sets up:

    docker compose -f docker/postgis/compose.yaml up -d --build --wait
    CURVATURE_TEST_POSTGIS='host=127.0.0.1 port=5432 dbname=curvature user=curvature password=curvature' pytest

Each test loads into a source of its own, which it deletes afterwards, so the
tests leave other sources in the database alone.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import json
import re
import subprocess
import uuid
import msgpack
import pytest

DSN = os.environ.get('CURVATURE_TEST_POSTGIS')
pytestmark = pytest.mark.skipif(not DSN, reason='CURVATURE_TEST_POSTGIS is not set')

if DSN:
    # With a database to test against, a missing psycopg2 is an error rather
    # than a reason to skip, so that CI can't pass without running these.
    import psycopg2

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bin', 'curvature-output-postgis')

@pytest.fixture
def db():
    from psycopg2.extensions import parse_dsn
    conn = psycopg2.connect(DSN)
    conn.autocommit = True
    yield conn, parse_dsn(DSN)
    conn.close()

@pytest.fixture
def source(db):
    conn, _ = db
    name = 'pytest-{}'.format(uuid.uuid4())
    yield name
    with conn.cursor() as cur:
        # Segments and their ways go with the source.
        cur.execute('DELETE FROM public.sources WHERE source = %s', (name,))

def road(n, curvature=100, surface='asphalt', highway='tertiary'):
    """A two-way collection, numbered n, about 1km north of the one before,
    as it would be after roll_up_curvature and roll_up_length."""
    lat = 44.0 + n * 0.01
    tags = {'highway': highway, 'name': 'Road {}'.format(n)}
    if surface is not None:
        tags['surface'] = surface
    return {'join_type': 'name', 'join_data': tags['name'], 'ways': [
        {'id': n * 10, 'refs': [n * 100, n * 100 + 1], 'tags': dict(tags), 'curvature': curvature, 'length': 150,
         'segments': [{'start': (lat, -73.0), 'end': (lat + 0.001, -73.001), 'length': 150, 'curvature': curvature}]},
        {'id': n * 10 + 1, 'refs': [n * 100 + 1, n * 100 + 2], 'tags': dict(tags, maxspeed='25 mph'), 'curvature': 0, 'length': 150,
         'segments': [{'start': (lat + 0.001, -73.001), 'end': (lat + 0.002, -73.0), 'length': 150, 'curvature': 0}]},
    ]}

class Load(object):
    def __init__(self, total, ignored, updated, failed, removed, bbox):
        self.total, self.ignored, self.updated, self.failed, self.removed, self.bbox = total, ignored, updated, failed, removed, bbox

def load(db, source, collections, *extra):
    _, params = db
    argv = [sys.executable, SCRIPT, '-s', '--source', source, '--database', params['dbname']]
    for key, flag in (('host', '--host'), ('port', '--port'), ('user', '--user'), ('password', '--password')):
        if key in params:
            argv += [flag, params[key]]
    argv += list(extra)
    stdin = b''.join(msgpack.packb(c, use_bin_type=True) for c in collections)
    result = subprocess.run(argv, input=stdin, capture_output=True)
    err = result.stderr.decode()
    assert result.returncode == 0, err
    counts = re.search(r'(\d+) segments in input\. (\d+) ignored, (\d+) successfully updated, (\d+) failed\.', err)
    assert counts, err
    removed = re.search(r'Removed (\d+) segments\.', err)
    out = result.stdout.decode()
    bbox = json.loads(out)['bbox'] if out else None
    return Load(*map(int, counts.groups()), removed=int(removed.group(1)) if removed else 0, bbox=bbox)

def stored(db, source):
    """The source's segments as {name: (curvature, length, paved, number of ways)}."""
    conn, _ = db
    with conn.cursor() as cur:
        cur.execute("""
            SELECT c.name, c.curvature, c.length, c.paved, count(w.id)
            FROM public.curvature_segments c
            JOIN public.sources s ON c.fk_source = s.id
            LEFT JOIN public.segment_ways w ON w.fk_segment = c.id
            WHERE s.source = %s
            GROUP BY c.id""", (source,))
        return {r[0]: r[1:] for r in cur.fetchall()}

def covers(bbox, n):
    """Answer whether a bbox [west, south, east, north] covers road n."""
    lat = 44.0 + n * 0.01
    west, south, east, north = bbox
    return south <= lat + 1e-6 and north >= lat + 0.002 - 1e-6 and west <= -73.001 + 1e-6 and east >= -73.0 - 1e-6

def test_first_load_stores_everything(db, source):
    result = load(db, source, [road(1), road(2), road(3, curvature=500)])
    assert (result.total, result.ignored, result.updated, result.failed) == (3, 0, 3, 0)
    assert stored(db, source) == {
        'Road 1': (100, 300, True, 2),
        'Road 2': (100, 300, True, 2),
        'Road 3': (500, 300, True, 2),
    }
    assert all(covers(result.bbox, n) for n in (1, 2, 3))

def test_way_tags_are_stored(db, source):
    load(db, source, [road(1)])
    conn, _ = db
    with conn.cursor() as cur:
        cur.execute("""
            SELECT w.position, w.id, h.tag_value, s.tag_value, m.tag_value, sm.tag_value
            FROM public.segment_ways w
            JOIN public.curvature_segments c ON w.fk_segment = c.id
            JOIN public.sources src ON c.fk_source = src.id
            JOIN public.tags h ON w.fk_highway = h.tag_id
            JOIN public.tags s ON w.fk_surface = s.tag_id
            JOIN public.tags m ON w.fk_maxspeed = m.tag_id
            JOIN public.tags sm ON w.fk_smoothness = sm.tag_id
            WHERE src.source = %s ORDER BY w.position""", (source,))
        assert cur.fetchall() == [
            (1, 10, 'tertiary', 'asphalt', 'unknown', 'unknown'),
            (2, 11, 'tertiary', 'asphalt', '25 mph', 'unknown'),
        ]

def test_geometry_is_stored_in_web_mercator(db, source):
    # Tile servers use the stored coordinates as is, so check them against
    # web Mercator's formula rather than a PostGIS transform, which would
    # undo any error of its own on the way back.
    import math
    load(db, source, [road(1)])
    conn, _ = db
    with conn.cursor() as cur:
        cur.execute("""
            SELECT ST_SRID(c.geom), ST_X(ST_StartPoint(c.geom)), ST_Y(ST_StartPoint(c.geom))
            FROM public.curvature_segments c
            JOIN public.sources s ON c.fk_source = s.id
            WHERE s.source = %s""", (source,))
        srid, x, y = cur.fetchone()
    lat, lon = road(1)['ways'][0]['segments'][0]['start']
    assert srid == 3857
    assert x == pytest.approx(6378137 * math.radians(lon), abs=0.01)
    assert y == pytest.approx(6378137 * math.asinh(math.tan(math.radians(lat))), abs=0.01)

def test_reload_of_same_input_changes_nothing(db, source):
    collections = [road(1), road(2), road(3)]
    load(db, source, collections)
    result = load(db, source, collections)
    assert (result.total, result.ignored, result.updated, result.failed, result.removed) == (3, 3, 0, 0, 0)
    assert result.bbox is None

def test_reload_updates_adds_and_removes(db, source):
    load(db, source, [road(1), road(2), road(3), road(4)])
    result = load(db, source, [road(1), road(2, curvature=700), road(3), road(5)])
    assert (result.total, result.ignored, result.updated, result.failed, result.removed) == (4, 2, 2, 0, 1)
    assert stored(db, source) == {
        'Road 1': (100, 300, True, 2),
        'Road 2': (700, 300, True, 2),
        'Road 3': (100, 300, True, 2),
        'Road 5': (100, 300, True, 2),
    }
    # The affected area covers the changed, removed and added roads, and
    # (being a box) whatever lies between them, but not road 1 below them.
    assert covers(result.bbox, 2) and covers(result.bbox, 4) and covers(result.bbox, 5)
    assert not covers(result.bbox, 1)

def test_reload_with_one_collection_removes_the_rest(db, source):
    load(db, source, [road(1), road(2), road(3)])
    result = load(db, source, [road(2)])
    assert result.removed == 2
    assert set(stored(db, source)) == {'Road 2'}

def test_empty_input_removes_nothing(db, source):
    load(db, source, [road(1), road(2)])
    result = load(db, source, [])
    assert result.removed == 0
    assert set(stored(db, source)) == {'Road 1', 'Road 2'}

def test_clear_replaces_everything(db, source):
    load(db, source, [road(1), road(2)])
    result = load(db, source, [road(2), road(3)], '--clear')
    assert (result.ignored, result.updated) == (0, 2)
    assert set(stored(db, source)) == {'Road 2', 'Road 3'}
    assert covers(result.bbox, 1) and covers(result.bbox, 3)

def test_unpaved_roads_are_not_stored(db, source):
    load(db, source, [road(1), road(2), road(3, surface=None)])
    assert stored(db, source)['Road 3'] == (100, 300, False, 2)
    result = load(db, source, [road(1), road(2, surface='gravel'), road(3, surface=None)])
    # Road 2 is now unpaved, so it is removed rather than updated.
    assert (result.ignored, result.updated, result.removed) == (2, 0, 1)
    assert set(stored(db, source)) == {'Road 1', 'Road 3'}

def test_duplicate_segments_in_input_fail(db, source):
    result = load(db, source, [road(1), road(1, curvature=300), road(2)])
    assert (result.updated, result.failed) == (2, 1)
    # The first of the duplicates wins.
    assert stored(db, source)['Road 1'][0] == 100

@pytest.mark.parametrize('batch_size', ['1', '2', '1000'])
def test_batch_size_does_not_change_the_result(db, source, batch_size):
    load(db, source, [road(n) for n in range(1, 6)], '--batch-size', batch_size)
    result = load(db, source, [road(1, curvature=9), road(1), road(2), road(3, curvature=900), road(6)], '--batch-size', batch_size)
    assert (result.total, result.ignored, result.updated, result.failed, result.removed) == (5, 1, 3, 1, 2)
    assert stored(db, source) == {
        'Road 1': (9, 300, True, 2),
        'Road 2': (100, 300, True, 2),
        'Road 3': (900, 300, True, 2),
        'Road 6': (100, 300, True, 2),
    }

def test_progress_file_ends_with_summary(db, source, tmp_path):
    progress = tmp_path / 'progress.txt'
    load(db, source, [road(1), road(2)], '--progress-file', str(progress))
    text = progress.read_text()
    assert text.startswith('{}: Finished\n'.format(source))
    assert '2 segments read. 0 ignored, 2 successfully updated, 0 failed.' in text
