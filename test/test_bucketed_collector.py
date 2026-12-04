# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import io
import subprocess
from collections import namedtuple
import msgpack
import pytest
from osmium import SimpleWriter
from curvature.collector import WayCollector
from curvature.bucketed_collector import BucketedCollector, bucket_of

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bin')

MockOSMWay = namedtuple('MockOSMWay', 'id, tags, nodes')
MockOSMNode = namedtuple('MockOSMNode', 'id, location, tags')
MockOSMRelation = namedtuple('MockOSMRelation', 'id, tags, members')

def canonical(value):
    # Collections compared as data: tuples become lists and dicts are sorted,
    # since msgpack and the two collectors build them in different orders.
    if isinstance(value, dict):
        return sorted((canonical(k), canonical(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return [canonical(v) for v in value]
    return value

def canonical_set(collections):
    return sorted(msgpack.packb(canonical(c), use_bin_type=True) for c in collections)

def collect(collector, path):
    collections = []
    collector.merge_networks = {'US:VT:Town': 'US:VT'}
    collector.parse(path, callback=collections.append)
    return collections

@pytest.fixture(scope='module')
def osm_file(tmp_path_factory):
    """Ways joined by route relation, by merged networks, by ref, by several
    refs, by name, and not at all; two unconnected streets with one name; a
    divided section; and tagged nodes."""
    path = str(tmp_path_factory.mktemp('bucketed') / 'roads.osm')
    f = SimpleWriter(path)
    signals = {'highway': 'traffic_signals'}
    for i in range(1, 60):
        f.add_node(MockOSMNode(i, (-73.0 - i / 1000, 43.7 + (i % 7) / 1000), signals if i in (3, 22, 41) else {}))
    ways = [
        (100, {'highway': 'primary', 'ref': 'VT 100'}, [1, 2, 3]),
        (101, {'highway': 'primary', 'name': 'Main Street'}, [3, 4, 5]),
        (102, {'highway': 'primary'}, [5, 6, 7]),
        (103, {'highway': 'secondary', 'ref': 'VT 140'}, [7, 8, 9]),
        (104, {'highway': 'secondary', 'ref': 'VT 140'}, [9, 10, 11]),
        (200, {'highway': 'primary', 'ref': 'US 2;VT 100'}, [20, 21, 22]),
        (201, {'highway': 'primary', 'ref': 'US 2'}, [22, 23]),
        (300, {'highway': 'residential', 'name': 'Main Street'}, [30, 31]),
        (301, {'highway': 'residential', 'name': 'Main Street'}, [32, 31]),
        (302, {'highway': 'residential', 'name': 'Main Street'}, [40, 41, 42]),
        (400, {'highway': 'primary', 'name': 'Route A'}, [50, 51]),
        (401, {'highway': 'primary', 'name': 'Route A', 'oneway': 'yes'}, [51, 52, 53]),
        (402, {'highway': 'primary', 'name': 'Route A', 'oneway': 'yes'}, [53, 54, 51]),
        (403, {'highway': 'primary', 'name': 'Route A'}, [53, 55]),
        (500, {'highway': 'service'}, [56, 57]),
        (501, {'highway': 'service'}, [58, 59]),
    ]
    for way_id, tags, refs in ways:
        f.add_way(MockOSMWay(way_id, tags, refs))
    relations = [
        (900, {'type': 'route', 'route': 'road', 'network': 'US:VT', 'ref': '100'}, [100, 101, 102]),
        (901, {'type': 'route', 'route': 'road', 'network': 'US:VT', 'ref': '140'}, [103]),
        (902, {'type': 'route', 'route': 'road', 'network': 'US:VT:Town', 'ref': '140'}, [104]),
    ]
    for relation_id, tags, way_ids in relations:
        f.add_relation(MockOSMRelation(relation_id, tags, [('w', w, '') for w in way_ids]))
    f.close()
    return path

@pytest.fixture(scope='module')
def expected(osm_file):
    return collect(WayCollector(), osm_file)

@pytest.mark.parametrize('num_buckets', [1, 3, 64])
def test_bucketed_collector_matches_way_collector(osm_file, expected, num_buckets, tmp_path):
    collections = collect(BucketedCollector(num_buckets=num_buckets, temp_dir=str(tmp_path)), osm_file)
    assert canonical_set(collections) == canonical_set(expected)

def test_fixture_covers_each_join_type(expected):
    assert {c['join_type'] for c in expected} == {'relation', 'ref', 'name', 'none'}
    assert any(way['nodes'] for c in expected for way in c['ways'])

def test_bucketed_collector_joins_in_worker_processes(osm_file, expected, tmp_path):
    collections = collect(BucketedCollector(num_buckets=4, jobs=2, temp_dir=str(tmp_path)), osm_file)
    assert canonical_set(collections) == canonical_set(expected)

def test_bucketed_collector_removes_its_bucket_files(osm_file, tmp_path):
    collect(BucketedCollector(num_buckets=4, temp_dir=str(tmp_path)), osm_file)
    assert os.listdir(tmp_path) == []

def test_bucket_of_is_stable_across_processes():
    keys = ['Main Street', ('relation', 'US:VT', '100')]
    code = ('import sys; sys.path.insert(0, {!r}); '
            'from curvature.bucketed_collector import bucket_of; '
            "print(bucket_of('Main Street', 97), bucket_of(('relation', 'US:VT', '100'), 97))"
            ).format(os.path.dirname(BIN))
    other = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert other.stdout.split() == [str(bucket_of(k, 97)) for k in keys]

def run_collect(*args):
    result = subprocess.run([sys.executable, os.path.join(BIN, 'curvature-collect')] + list(args), capture_output=True)
    assert result.returncode == 0, result.stderr.decode()
    return list(msgpack.Unpacker(io.BytesIO(result.stdout), raw=False, strict_map_key=False))

@pytest.mark.parametrize('extra', [[], ['--jobs', '2']])
def test_collect_cli_with_buckets_matches_without(osm_file, tmp_path, extra):
    merge = ['--merge_networks', 'US:VT:Town=US:VT']
    plain = run_collect(*merge, osm_file)
    bucketed = run_collect(*merge, '--buckets', '5', '--temp_dir', str(tmp_path), *extra, osm_file)
    assert canonical_set(bucketed) == canonical_set(plain)

def test_join_bucket_adds_the_ways_of_its_parts_in_id_order(tmp_path, monkeypatch):
    # Ties in way_sort_key are broken by the order ways are added in, so the
    # parts written by split pass B workers must be merged back into file order.
    from curvature import bucketed_collector
    parts = [[1, 4, 5, 9], [2, 3, 8], [6, 7]]
    paths = []
    for n, ids in enumerate(parts):
        path = str(tmp_path / 'part-{}.msgpack'.format(n))
        with open(path, 'wb') as f:
            for way_id in ids:
                way = {'id': way_id, 'tags': {'name': 'Main Street', 'highway': 'residential'}, 'refs': [way_id, way_id + 100],
                       'coords': [(0.0, way_id), (0.0, way_id + 0.5)], 'nodes': {}}
                f.write(msgpack.packb(['Main Street', 'name', 'Main Street', way], use_bin_type=True))
        paths.append(path)
    added = []
    original = bucketed_collector.WayCollector.add_way_to_route
    def record(self, key, join_type, join_data, way):
        added.append(way['id'])
        return original(self, key, join_type, join_data, way)
    monkeypatch.setattr(bucketed_collector.WayCollector, 'add_way_to_route', record)
    bucketed_collector.join_bucket(paths, str(tmp_path / 'joined.msgpack'))
    assert added == list(range(1, 10))
