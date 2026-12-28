# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import io
import json
import urllib.error

import mercantile
import pytest

from curvature.purge_tools import (
    DEFAULT_TILESETS, CloudflareError, CloudflarePurger, TileSet,
    choose_cut_zoom, plan_purge, plan_purges, select_tilesets, tiles_touching, widen)
from curvature.tile_tools import BBox

HOST = 'tile.example.com'
VERMONT_TOWN = BBox(-72.80, 44.15, -72.70, 44.25)
BRAZIL = BBox(-72.711068, -32.009236, -34.84195, 2.822131)
BURUNDI = BBox(29.709567, -4.698707, 29.725768, -4.629585)
# Fiji's islands straddle the antimeridian.
FIJI = BBox(177.0, -19.2, -179.8, -16.0)


def covered(plan, ts, tile):
    """Whether a purge plan clears one tile of one tile set."""
    # A prefix purge is a plain string prefix of host + path.
    url = '{}/{}/q/{}.{}'.format(HOST, ts.path, mercantile.quadkey(tile), ts.ext)
    return any(url.startswith(p) for p in plan.prefixes)


def whole_tiles(plan, path):
    """The quadkeys of the single tiles of one tile set that a plan purges by
    their whole file names."""
    names = [p.split('/q/')[1] for p in plan.prefixes if '/{}/'.format(path) in p]
    return {name.split('.')[0] for name in names if '.' in name}


@pytest.mark.parametrize('bbox', [VERMONT_TOWN, BRAZIL, BURUNDI, FIJI])
def test_every_touched_tile_is_purged(bbox):
    plan = plan_purge(bbox, [HOST])
    # Every zoom down to two past the cut; deeper ones sit under the same
    # prefixes, and a country has millions of tiles there.
    deepest = plan.cut_zooms[0] + 2
    for ts in DEFAULT_TILESETS:
        for zoom in range(ts.minzoom, min(ts.maxzoom, deepest) + 1):
            for tile in tiles_touching(bbox, zoom):
                assert covered(plan, ts, tile), (ts.path, tile)


def test_untouched_tiles_are_not_purged():
    plan = plan_purge(VERMONT_TOWN, [HOST])
    ts = DEFAULT_TILESETS[0]
    # Tiles in California, at every zoom from the cut down.
    for zoom in range(plan.cut_zooms[0], 15):
        tile = mercantile.tile(-121.9, 37.3, zoom)
        assert not covered(plan, ts, tile), tile


def test_large_tiles_are_purged_without_the_tiles_under_them():
    plan = plan_purge(VERMONT_TOWN, [HOST])
    # California is under the same z1 tile as Vermont, but not the same z5 one.
    for ts in (DEFAULT_TILESETS[0], DEFAULT_TILESETS[2]):
        assert not covered(plan, ts, mercantile.tile(-121.9, 37.3, 5))
        assert covered(plan, ts, mercantile.tile(-72.75, 44.2, 5))


def test_small_area_gets_deepest_cut():
    assert choose_cut_zoom(BURUNDI, max_cut=12) == 12


def test_country_gets_a_shallow_cut_within_the_prefix_budget():
    cut = choose_cut_zoom(BRAZIL, max_prefix_tiles=32)
    assert 3 <= cut < 8
    assert len(tiles_touching(BRAZIL, cut)) <= 32
    assert len(tiles_touching(BRAZIL, cut + 1)) > 32


def test_prefix_count_per_tileset_is_bounded():
    plan = plan_purge(BRAZIL, [HOST], max_prefix_tiles=32)
    for ts in DEFAULT_TILESETS:
        n = sum(1 for p in plan.prefixes
                if p.startswith('{}/{}/'.format(HOST, ts.path)) and not p.endswith('.' + ts.ext))
        assert n <= 32


def test_tilesets_are_purged_only_at_their_zooms():
    plan = plan_purge(BURUNDI, [HOST], max_cut=12)
    # lt1000 starts at z9, so nothing shallower is purged...
    assert {len(q) for q in whole_tiles(plan, 'v2/vector/lt1000')} == {9, 10, 11}
    # ...and rasters stop at z9, so with a z12 cut each is purged by name.
    assert {len(q) for q in whole_tiles(plan, 'v2/raster/gte1000')} == set(range(2, 10))
    assert all(p.endswith('.png') for p in plan.prefixes if '/v2/raster/' in p)


def test_prefix_format():
    plan = plan_purge(BURUNDI, [HOST], tilesets=(TileSet('v2/vector/gte1000', 'mvt', 0, 19),))
    assert all(p.startswith(HOST + '/v2/vector/gte1000/q/') for p in plan.prefixes)
    assert not any('://' in p for p in plan.prefixes)
    assert '{}/v2/vector/gte1000/q/.mvt'.format(HOST) in plan.prefixes  # z0


def test_buffer_reaches_the_neighbouring_tile():
    # A point just west of the edge between two z10 tiles, halfway up.
    b = mercantile.bounds(mercantile.tile(-72.75, 44.2, 10))
    middle = (b.north + b.south) / 2
    bbox = BBox(b.east - 0.0001, middle, b.east - 0.0001, middle)
    assert len(tiles_touching(bbox, 10, buffer=0)) == 1
    # (Half a tile from the middle reaches the top and bottom edges exactly,
    # which count as touching, so use less here.)
    assert len(tiles_touching(bbox, 10, buffer=0.25)) == 2


def test_widen_crosses_the_antimeridian():
    west, south, east, north = widen(BBox(179.9, 0, 179.95, 1), 4)
    assert west > east  # now crosses it
    tiles = tiles_touching(BBox(179.9, 0, 179.95, 1), 4)
    assert {t.x for t in tiles} == {0, 15}


def test_widen_whole_world_stays_whole():
    assert widen(BBox(-180, -80, 180, 80), 3)[0::2] == (-180.0, 180.0)


def test_several_hosts_and_areas():
    plan = plan_purges([BURUNDI, VERMONT_TOWN], [HOST, 'tile2.example.com'])
    assert len(plan.cut_zooms) == 2
    assert any(p.startswith('tile2.example.com/') for p in plan.prefixes)
    assert any(p.startswith(HOST + '/') for p in plan.prefixes)


def test_min_cut_must_leave_something_unpurged():
    with pytest.raises(ValueError):
        plan_purge(BURUNDI, [HOST], min_cut=0)


def test_select_tilesets_keeps_only_the_named_ones():
    vector = select_tilesets(['v2/vector/lt1000', 'v2/vector/gte1000'])
    assert [ts.path for ts in vector] == ['v2/vector/gte1000', 'v2/vector/lt1000']
    plan = plan_purge(VERMONT_TOWN, [HOST], tilesets=vector)
    assert plan.prefixes
    assert not any('/raster/' in p for p in plan.prefixes)


def test_select_tilesets_rejects_unknown_paths():
    with pytest.raises(ValueError, match='v2/raster/lt1000'):
        select_tilesets(['v2/raster/lt1000'])


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class FakeCloudflare:
    """Answers urlopen() calls, rate-limiting the first `limited` of them."""

    def __init__(self, limited=0, success=True):
        self.bodies = []
        self.limited = limited
        self.success = success

    def __call__(self, request, timeout=None):
        assert request.get_header('Authorization') == 'Bearer secret'
        assert request.full_url.endswith('/zones/zone123/purge_cache')
        if self.limited:
            self.limited -= 1
            raise urllib.error.HTTPError(request.full_url, 429, 'Too Many Requests',
                                         {'Retry-After': '7'}, io.BytesIO(b'{}'))
        self.bodies.append(json.loads(request.data))
        return FakeResponse(json.dumps({'success': self.success, 'errors': []}).encode())


def test_purger_batches_by_100():
    plan = plan_purge(BRAZIL, [HOST])
    fake = FakeCloudflare()
    requests = CloudflarePurger('zone123', 'secret', urlopen=fake).purge(plan)
    assert requests == len(fake.bodies)
    # By prefix only: purging by URL misses the copies cached for browsers.
    assert all(list(b) == ['prefixes'] and len(b['prefixes']) <= 100 for b in fake.bodies)
    assert {p for b in fake.bodies for p in b['prefixes']} == plan.prefixes


def test_purger_waits_when_rate_limited():
    slept = []
    fake = FakeCloudflare(limited=2)
    plan = plan_purge(BURUNDI, [HOST])
    CloudflarePurger('zone123', 'secret', urlopen=fake, sleep=slept.append).purge(plan)
    assert slept == [7, 7]


def test_purger_reports_failure():
    fake = FakeCloudflare(success=False)
    with pytest.raises(CloudflareError):
        CloudflarePurger('zone123', 'secret', urlopen=fake).purge(plan_purge(BURUNDI, [HOST]))
