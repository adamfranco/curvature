"""Input whose ways already carry their node locations, as written by
curvature-prepare or osmium add-locations-to-ways."""
# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import io
import shutil
import subprocess
import msgpack
import osmium
import pytest
from osmium.osm.mutable import Node, Way, Relation
from curvature.collector import WayCollector, has_locations_on_ways
from curvature.bucketed_collector import BucketedCollector

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bin')

def canonical(value):
    if isinstance(value, dict):
        return sorted((canonical(k), canonical(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return [canonical(v) for v in value]
    return value

def canonical_set(collections):
    return sorted(msgpack.packb(canonical(c), use_bin_type=True) for c in collections)

def collect(collector, path):
    collections = []
    collector.parse(path, callback=collections.append)
    return collections

def write_plain(path):
    """Roads joined by relation, ref and name, a divided section, an unjoined way,
    a tagged node, and a non-highway way."""
    w = osmium.SimpleWriter(path)
    for i in range(1, 30):
        tags = {'highway': 'traffic_signals'} if i in (3, 12) else {}
        w.add_node(Node(id=i, location=(-73.0 - i / 1000, 43.7 + (i % 5) / 1000), tags=tags))
    ways = [
        (100, {'highway': 'primary', 'ref': 'VT 100'}, [1, 2, 3]),
        (101, {'highway': 'primary', 'name': 'Main Street'}, [3, 4, 5]),
        (102, {'highway': 'primary', 'ref': 'US 2'}, [10, 11, 12]),
        (103, {'highway': 'primary', 'ref': 'US 2'}, [12, 13]),
        (200, {'highway': 'primary', 'name': 'Route A'}, [20, 21]),
        (201, {'highway': 'primary', 'name': 'Route A', 'oneway': 'yes'}, [21, 22, 23]),
        (202, {'highway': 'primary', 'name': 'Route A', 'oneway': 'yes'}, [23, 24, 21]),
        (203, {'highway': 'primary', 'name': 'Route A'}, [23, 25]),
        (300, {'highway': 'service'}, [26, 27]),
        (400, {'waterway': 'stream'}, [28, 29]),
    ]
    for way_id, tags, refs in ways:
        w.add_way(Way(id=way_id, tags=tags, nodes=refs))
    w.add_relation(Relation(id=900, tags={'type': 'route', 'route': 'road', 'network': 'US:VT', 'ref': '100'},
                            members=[('w', 100, ''), ('w', 101, '')]))
    w.close()
    return path

def add_locations_to_ways(plain, path):
    # What osmium add-locations-to-ways does: locations on the ways, tagged nodes only.
    w = osmium.SimpleWriter(osmium.io.File(path, 'pbf,locations_on_ways=true'))
    for obj in osmium.FileProcessor(plain).with_locations():
        if obj.is_node():
            if obj.tags:
                w.add_node(obj)
        elif obj.is_way():
            w.add_way(obj)
        else:
            w.add_relation(obj)
    w.close()
    return path

@pytest.fixture(scope='module')
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp('prelocated')
    plain = write_plain(str(d / 'plain.osm'))
    plain_pbf = str(d / 'plain.osm.pbf')
    w = osmium.SimpleWriter(plain_pbf)
    for obj in osmium.FileProcessor(plain):
        getattr(w, 'add_' + {'n': 'node', 'w': 'way', 'r': 'relation'}[obj.type_str()])(obj)
    w.close()
    return {'plain': plain, 'plain_pbf': plain_pbf, 'located': add_locations_to_ways(plain, str(d / 'located.osm.pbf'))}

@pytest.fixture(scope='module')
def expected(files):
    return canonical_set(collect(WayCollector(), files['plain']))

def test_has_locations_on_ways(files):
    assert has_locations_on_ways(files['located'])
    assert not has_locations_on_ways(files['plain_pbf'])
    assert not has_locations_on_ways(files['plain'])

def test_located_fixture_has_only_tagged_nodes(files):
    assert sorted(o.id for o in osmium.FileProcessor(files['located'], osmium.osm.NODE)) == [3, 12]

def test_way_collector_reads_located_input(files, expected):
    assert canonical_set(collect(WayCollector(), files['located'])) == expected

@pytest.mark.parametrize('node_index', ['sparse_mem_array', 'none'])
def test_bucketed_collector_reads_located_input(files, expected, node_index, tmp_path):
    collector = BucketedCollector(num_buckets=3, temp_dir=str(tmp_path), node_index=node_index)
    assert canonical_set(collect(collector, files['located'])) == expected

@pytest.mark.parametrize('jobs', [2, 3])
@pytest.mark.parametrize('to_stream', [False, True])
def test_bucketed_collector_splits_pass_b_on_located_input(files, expected, jobs, to_stream, tmp_path):
    collector = BucketedCollector(num_buckets=3, jobs=jobs, temp_dir=str(tmp_path))
    if to_stream:
        # As curvature-collect does: joined and unjoined collections are
        # copied to the stream packed.
        collector.output_stream = io.BytesIO()
        collector.parse(files['located'], callback=None)
        collections = list(msgpack.Unpacker(io.BytesIO(collector.output_stream.getvalue()),
                                            raw=False, strict_map_key=False))
    else:
        collections = collect(collector, files['located'])
    assert collector.num_parts == jobs
    assert canonical_set(collections) == expected
    assert os.listdir(tmp_path) == []

def test_bucketed_collector_keeps_pass_b_in_one_process_with_a_node_index(files, expected, tmp_path):
    # Each worker would need its own node location index.
    collector = BucketedCollector(num_buckets=3, jobs=2, temp_dir=str(tmp_path))
    assert canonical_set(collect(collector, files['plain_pbf'])) == expected
    assert collector.num_parts == 1

def test_fixture_is_not_trivial(files):
    collections = collect(WayCollector(), files['plain'])
    assert {c['join_type'] for c in collections} == {'relation', 'ref', 'name', 'none'}
    assert any(way['nodes'] for c in collections for way in c['ways'])

def test_curvature_prepare(files, expected, tmp_path):
    if shutil.which('osmium') is None:
        if os.environ.get('CURVATURE_REQUIRE_OSMIUM'):
            pytest.fail('osmium-tool is required (CURVATURE_REQUIRE_OSMIUM is set) but not installed')
        pytest.skip('needs osmium-tool')
    output = str(tmp_path / 'prepared.osm.pbf')
    result = subprocess.run([os.path.join(BIN, 'curvature-prepare'), '-t', str(tmp_path), files['plain_pbf'], output],
                            capture_output=True)
    assert result.returncode == 0, result.stderr.decode()
    assert os.listdir(tmp_path) == ['prepared.osm.pbf']
    assert has_locations_on_ways(output)
    assert sorted(o.id for o in osmium.FileProcessor(output, osmium.osm.NODE)) == [3, 12]
    assert sorted(o.id for o in osmium.FileProcessor(output, osmium.osm.WAY)) == [100, 101, 102, 103, 200, 201, 202, 203, 300]
    assert canonical_set(collect(WayCollector(), output)) == expected

def test_curvature_prepare_rejects_missing_input(tmp_path):
    result = subprocess.run([os.path.join(BIN, 'curvature-prepare'), str(tmp_path / 'missing.osm.pbf'), str(tmp_path / 'out.osm.pbf')],
                            capture_output=True)
    assert result.returncode != 0
