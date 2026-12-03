"""End-to-end tests of the command-line tools, run as the processing chains
run them: curvature-collect, then curvature-pp stages, then an output, with
msgpack streamed from each to the next."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import io
import json
import subprocess
import xml.etree.ElementTree as ET
from collections import namedtuple
import msgpack
import pytest
from osmium import SimpleWriter

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bin')

MockOSMWay = namedtuple('MockOSMWay', 'id, tags, nodes')
MockOSMNode = namedtuple('MockOSMNode', 'id, location, tags')

def run(script, *args, input=b''):
    result = subprocess.run([sys.executable, os.path.join(BIN, script)] + list(args), input=input, capture_output=True)
    assert result.returncode == 0, result.stderr.decode()
    return result.stdout

def pipeline(osm_file, *stages):
    """Run curvature-collect on osm_file and then each curvature-pp stage,
    where a stage is a list of curvature-pp arguments. Answer the msgpack
    output of the last stage."""
    data = run('curvature-collect', osm_file)
    for stage in stages:
        data = run('curvature-pp', *stage, input=data)
    return data

ROAD_ID_WINDING = 1000
ROAD_ID_STRAIGHT = 2000
ROAD_ID_GRAVEL = 3000

@pytest.fixture(scope='module')
def osm_file(tmp_path_factory):
    """A winding paved road, split into two ways that share a ref, a straight
    road, and a winding gravel track."""
    path = str(tmp_path_factory.mktemp('cli') / 'roads.osm')
    f = SimpleWriter(path)
    nodes = []
    ways = []

    def winding(first_node, lat0, lon0, count):
        # A tight zig-zag: ~20m steps that turn sharply back and forth.
        refs = []
        for i in range(count):
            lat = lat0 + i * 0.00012
            lon = lon0 + (0.00015 if i % 2 else 0)
            nodes.append((first_node + i, (lon, lat), {}))
            refs.append(first_node + i)
        return refs

    refs = winding(1, 44.0, -73.0, 41)
    ways.append((ROAD_ID_WINDING, {'highway': 'secondary', 'ref': 'VT 1', 'name': 'Twisty Rd', 'surface': 'asphalt'}, refs[:21]))
    ways.append((ROAD_ID_WINDING + 1, {'highway': 'secondary', 'ref': 'VT 1', 'name': 'Twisty Rd', 'surface': 'asphalt'}, refs[20:]))

    straight = []
    for i in range(20):
        nodes.append((500 + i, (-72.5, 44.0 + i * 0.001), {}))
        straight.append(500 + i)
    ways.append((ROAD_ID_STRAIGHT, {'highway': 'secondary', 'name': 'Straight Rd', 'surface': 'asphalt'}, straight))

    ways.append((ROAD_ID_GRAVEL, {'highway': 'track', 'name': 'Gravel Track', 'surface': 'gravel'}, winding(900, 44.5, -73.0, 41)))

    for node_id, location, tags in nodes:
        f.add_node(MockOSMNode(node_id, location, tags))
    for way_id, tags, refs in ways:
        f.add_way(MockOSMWay(way_id, tags, refs))
    f.close()
    return path

PREPARE = [
    ['add_segments'],
    ['add_segment_length_and_radius'],
    ['add_segment_curvature'],
    ['filter_segment_deflections'],
    ['split_collections_on_straight_segments', '--length', '2414'],
    ['roll_up_length'],
    ['roll_up_curvature'],
]

@pytest.fixture(scope='module')
def prepared(osm_file):
    return pipeline(osm_file, *PREPARE)

def collections_by_name(data):
    return {c['ways'][0]['tags']['name']: c for c in msgpack.Unpacker(io.BytesIO(data), raw=False, strict_map_key=False)}

def collection_curvature(c):
    return sum(w['curvature'] for w in c['ways'])

def test_collect_joins_ways_by_ref(osm_file):
    collections = list(msgpack.Unpacker(io.BytesIO(run('curvature-collect', osm_file)), raw=False, strict_map_key=False))
    by_first_way = {c['ways'][0]['id']: c for c in collections}
    assert [w['id'] for w in by_first_way[ROAD_ID_WINDING]['ways']] == [ROAD_ID_WINDING, ROAD_ID_WINDING + 1]
    assert ROAD_ID_STRAIGHT in by_first_way
    assert ROAD_ID_GRAVEL in by_first_way

MockOSMRelation = namedtuple('MockOSMRelation', 'id, tags, members')

def test_collect_merges_networks(tmp_path):
    path = str(tmp_path / 'networks.osm')
    f = SimpleWriter(path)
    for i in range(1, 6):
        f.add_node(MockOSMNode(i, (-73.0 - i / 1000, 43.7), {}))
    f.add_way(MockOSMWay(100, {'highway': 'secondary'}, [1, 2, 3]))
    f.add_way(MockOSMWay(101, {'highway': 'secondary'}, [3, 4, 5]))
    for relation_id, network, way_id in [(900, 'US:VT', 100), (901, 'US:VT:Town', 101)]:
        f.add_relation(MockOSMRelation(relation_id,
            {'type': 'route', 'route': 'road', 'network': network, 'ref': '140'},
            [('w', way_id, '')]))
    f.close()
    def joins(*args):
        data = run('curvature-collect', *args, path)
        return sorted((c['join_data'], [w['id'] for w in c['ways']])
                      for c in msgpack.Unpacker(io.BytesIO(data), raw=False, strict_map_key=False))
    assert joins() == [('US:VT 140', [100]), ('US:VT:Town 140', [101])]
    assert joins('--merge_networks', 'US:VT:Town=US:VT') == [('US:VT 140', [100, 101])]

@pytest.mark.parametrize('value', ['US:VT:Town', 'US:VT:Town=', '=US:VT'])
def test_collect_rejects_malformed_merge_networks(osm_file, value):
    result = subprocess.run([sys.executable, os.path.join(BIN, 'curvature-collect'),
                             '--merge_networks', value, osm_file], capture_output=True)
    assert result.returncode != 0
    assert b'network=merged-into-network' in result.stderr

def test_collect_rejects_missing_file(tmp_path):
    result = subprocess.run([sys.executable, os.path.join(BIN, 'curvature-collect'), str(tmp_path / 'nope.osm')], capture_output=True)
    assert result.returncode != 0
    assert b'no such file' in result.stderr

def test_pipeline_finds_curvy_roads(prepared):
    collections = collections_by_name(prepared)
    assert collection_curvature(collections['Twisty Rd']) > 300
    assert collection_curvature(collections['Gravel Track']) > 300
    assert collection_curvature(collections.get('Straight Rd', {'ways': [{'curvature': 0}]})) == 0

def test_pipeline_filters(osm_file):
    data = pipeline(osm_file, *PREPARE,
        ['filter_out_ways_with_tag', '--tag', 'surface', '--values', 'unpaved,gravel,dirt'],
        ['filter_collections_by_curvature', '--min', '300'],
        ['sort_collections_by_sum', '--key', 'curvature', '--direction', 'DESC'])
    assert list(collections_by_name(data)) == ['Twisty Rd']

def test_output_tab(prepared):
    lines = run('curvature-output-tab', '--units', 'km', input=prepared).decode().splitlines()
    assert lines[0].split('\t') == ['Curvature', 'Length (km)', 'Name', 'Highway', 'Surface', 'Id']
    rows = {line.split('\t')[2]: line.split('\t') for line in lines[1:] if line}
    assert int(rows['Twisty Rd (VT 1)'][0]) > 300
    assert rows['Twisty Rd (VT 1)'][3:5] == ['secondary', 'asphalt']
    assert len(rows['Twisty Rd (VT 1)'][5]) == 40

def test_output_geojson(prepared):
    data = json.loads(run('curvature-output-geojson', input=prepared))
    assert data['type'] == 'FeatureCollection'
    names = [f['properties']['name'] for f in data['features']]
    assert 'Twisty Rd (VT 1)' in names
    twisty = data['features'][names.index('Twisty Rd (VT 1)')]
    coords = twisty['geometry']['coordinates']
    # GeoJSON is lon, lat.
    assert coords[0] == pytest.approx([-73.0, 44.0])

@pytest.mark.parametrize('script', ['curvature-output-kml', 'curvature-output-kml-curve-radius', 'curvature-output-kml-surfaces'])
def test_output_kml(prepared, script):
    root = ET.fromstring(run(script, input=prepared))
    kml = '{http://www.opengis.net/kml/2.2}'
    assert root.tag == kml + 'kml'
    assert len(list(root.iter(kml + 'Placemark'))) >= 3
    defined = {s.get('id') for s in root.iter(kml + 'Style')}
    used = {u.text.lstrip('#') for u in root.iter(kml + 'styleUrl')}
    assert used <= defined

def test_curvature_pp_reports_unknown_post_processor(prepared):
    result = subprocess.run([sys.executable, os.path.join(BIN, 'curvature-pp'), 'no_such_processor'], input=prepared, capture_output=True)
    assert result.returncode != 0
    assert b'ModuleNotFoundError' in result.stderr
