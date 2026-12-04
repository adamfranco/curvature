"""End-to-end tests: collect an OSM file in each of the ways curvature-collect
can, run the full post-processing chain of processing_chains/adams_default.sh
on each, and check that they all give the same roads.

The collection modes are:
  plain              curvature-collect
  buckets            curvature-collect --buckets
  buckets-jobs       curvature-collect --buckets --jobs 2
  prepared           curvature-prepare, then curvature-collect
  prepared-buckets   curvature-prepare, then curvature-collect --buckets --jobs 2

The prepared modes need osmium-tool. They are skipped without it, unless
CURVATURE_REQUIRE_OSMIUM is set, as it is in CI, where they fail instead.

Set CURVATURE_TEST_EXTRACT to the path of a real .osm.pbf extract, such as a
Geofabrik download, to also compare the modes on it. CI does this with a small
extract.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import io
import shutil
import subprocess
import threading
import zipfile
import xml.etree.ElementTree as ET
import msgpack
import pytest
from osmium.osm.mutable import Node, Way, Relation
import osmium

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, 'bin')
KML = '{http://www.opengis.net/kml/2.2}'

HIGHWAY_TYPES = 'motorway,trunk,primary,secondary,tertiary,unclassified,residential,service,motorway_link,trunk_link,primary_link,secondary_link,service'
MERGE_NETWORKS = 'US:VT:Town=US:VT'

# The post processors of processing_chains/adams_default.sh, in its order.
ADAMS_DEFAULT_CHAIN = [
    ['filter_out_ways_with_tag', '--tag', 'surface', '--values', 'unpaved,compacted,dirt,gravel,fine_gravel,sand,grass,ground,pebblestone,mud,clay,dirt/sand,soil'],
    ['filter_out_ways_with_tag', '--tag', 'service', '--values', 'driveway,parking_aisle,drive-through,parking,bus,emergency_access,alley'],
    ['filter_out_ways_with_tag', '--tag', 'area', '--values', 'yes'],
    ['filter_out_ways_with_tag', '--tag', 'golf', '--values', 'cartpath'],
    ['filter_out_ways_with_tag', '--tag', 'access', '--values', 'no'],
    ['filter_out_ways_with_tag', '--tag', 'vehicle', '--values', 'no'],
    ['filter_out_ways_with_tag', '--tag', 'motor_vehicle', '--values', 'no'],
    ['filter_out_ways', '--match', 'And(TagEmpty("name"), TagEmpty("ref"), TagEquals("highway", "residential"), TagEquals("tiger:reviewed", "no"))'],
    ['filter_out_ways', '--match', 'And(TagEquals("highway", "raceway"), TagEquals("sport", "motocross"))'],
    ['filter_out_ways', '--match', 'And(TagEquals("highway", "service"), Or(TagEquals("access", "private"), TagEquals("motor_vehicle", "private"), TagEquals("vehicle", "private")))'],
    ['add_segments'],
    ['add_segment_length_and_radius'],
    ['add_segment_curvature'],
    ['filter_segment_deflections'],
    ['squash_curvature_for_tagged_ways', '--tag', 'junction', '--values', 'roundabout,circular'],
    ['squash_curvature_for_tagged_ways', '--tag', 'traffic_calming'],
    ['squash_curvature_for_ways', '--match', 'TagAndValueRegex("^parking:lane:(both|left|right)", "parallel|diagonal|perpendicular|marked")'],
    ['squash_curvature_for_ways', '--match', 'TagAndValueRegex("^parking:lane:(both|left|right):(parallel|diagonal|perpendicular)", "^(on_street|on_kerb|half_on_kerb|painted_area_only)$")'],
    ['squash_curvature_near_way_tag_change', '--tag', 'junction', '--only-values', 'roundabout,circular', '--distance', '30'],
    ['squash_curvature_near_way_tag_change', '--tag', 'oneway', '--ignored-values', 'no', '--distance', '30'],
    ['squash_curvature_near_tagged_nodes', '--tag', 'highway', '--values', 'stop,give_way,traffic_signals,crossing,mini_roundabout,traffic_calming', '--distance', '30'],
    ['squash_curvature_near_tagged_nodes', '--tag', 'traffic_calming', '--distance', '30'],
    ['squash_curvature_near_tagged_nodes', '--tag', 'barrier', '--distance', '30'],
    ['split_collections_on_straight_segments', '--length', '2414'],
    ['roll_up_length'],
    ['roll_up_curvature'],
    ['filter_collections_by_curvature', '--min', '300'],
    ['sort_collections_by_sum', '--key', 'curvature', '--direction', 'DESC'],
]

MODES = ['plain', 'buckets', 'buckets-jobs', 'prepared', 'prepared-buckets', 'prepared-buckets-jobs']

def require_osmium():
    if shutil.which('osmium'):
        return
    if os.environ.get('CURVATURE_REQUIRE_OSMIUM'):
        pytest.fail('osmium-tool is required (CURVATURE_REQUIRE_OSMIUM is set) but not installed')
    pytest.skip('needs osmium-tool')

def run(args, input=b''):
    result = subprocess.run(args, input=input, capture_output=True)
    assert result.returncode == 0, '{} failed:\n{}'.format(' '.join(args), result.stderr.decode())
    return result.stdout

def prepare(input_file, work_dir):
    require_osmium()
    output = os.path.join(work_dir, 'prepared.osm.pbf')
    if not os.path.exists(output):
        run([os.path.join(BIN, 'curvature-prepare'), '-t', work_dir, input_file, output])
    return output

def collect(mode, input_file, work_dir):
    """The msgpack output of curvature-collect on input_file in the given mode."""
    args = ['--highway_types', HIGHWAY_TYPES, '--merge_networks', MERGE_NETWORKS]
    if mode.startswith('prepared'):
        input_file = prepare(input_file, work_dir)
    if 'buckets' in mode:
        args += ['--buckets', '8', '--temp_dir', work_dir]
    if mode.endswith('-jobs'):
        # On prepared input this splits pass B as well as pass C.
        args += ['--jobs', '2']
    return run([sys.executable, os.path.join(BIN, 'curvature-collect')] + args + [input_file])

def post_process(data):
    """Pipe msgpack data through ADAMS_DEFAULT_CHAIN, all stages at once as the
    processing chain does."""
    processes = []
    previous = None
    for stage in ADAMS_DEFAULT_CHAIN:
        p = subprocess.Popen([sys.executable, os.path.join(BIN, 'curvature-pp')] + stage,
                             stdin=previous.stdout if previous else subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if previous:
            previous.stdout.close()
        processes.append(p)
        previous = p
    first = processes[0]
    # Write the input from another thread, so that a full pipe can't block us
    # before we start reading the output.
    writer = threading.Thread(target=lambda: (first.stdin.write(data), first.stdin.close()))
    writer.start()
    output = processes[-1].stdout.read()
    writer.join()
    for stage, p in zip(ADAMS_DEFAULT_CHAIN, processes):
        p.wait()
        assert p.returncode == 0, 'curvature-pp {} failed:\n{}'.format(stage[0], p.stderr.read().decode())
        p.stderr.close()
    processes[-1].stdout.close()
    return output

def unpack(data):
    return list(msgpack.Unpacker(io.BytesIO(data), raw=False, strict_map_key=False))

def canonical(value):
    # Dicts are compared regardless of key order, and tuples as lists.
    if isinstance(value, dict):
        return sorted((canonical(k), canonical(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return [canonical(v) for v in value]
    return value

def canonical_set(collections):
    return sorted(msgpack.packb(canonical(c), use_bin_type=True) for c in collections)

def placemarks(kml):
    root = ET.fromstring(kml)
    return sorted(ET.tostring(p) for p in root.iter(KML + 'Placemark'))

# A synthetic region

def zigzag(first_id, count, lat0, lon0):
    """Nodes of a road that turns sharply back and forth every ~13m."""
    return [(first_id + i, (lon0 + (0.00015 if i % 2 else 0), lat0 + i * 0.00012))
            for i in range(count)]

@pytest.fixture(scope='module')
def region(tmp_path_factory):
    """A small region with the kinds of mapping the chain treats specially:
    a twisty road split across route relations in merged networks and a ref,
    with a traffic signal; a twisty divided section; a gravel track; a
    driveway; a straight road; same-named streets that don't meet; a road
    using a node that is missing from the extract; and things that aren't
    roads."""
    path = str(tmp_path_factory.mktemp('region') / 'region.osm.pbf')
    nodes = {}
    ways = []
    relations = []

    def add_nodes(points, tags_by_id=None):
        for node_id, location in points:
            nodes[node_id] = (location, (tags_by_id or {}).get(node_id, {}))
        return [node_id for node_id, location in points]

    # Twisty Rd: 300 nodes, three ways joined through relations in merged
    # networks, with a traffic signal on it.
    twisty = add_nodes(zigzag(1, 300, 44.0, -73.0), {150: {'highway': 'traffic_signals'}})
    road = {'highway': 'secondary', 'name': 'Twisty Rd', 'surface': 'asphalt'}
    ways += [(1000, dict(road, ref='VT 1'), twisty[:101]),
             (1001, dict(road, ref='VT 1'), twisty[100:201]),
             (1002, dict(road, ref='VT 1'), twisty[200:])]
    relations += [(9000, {'type': 'route', 'route': 'road', 'network': 'US:VT', 'ref': '1'}, [1000, 1001]),
                  (9001, {'type': 'route', 'route': 'road', 'network': 'US:VT:Town', 'ref': '1'}, [1002])]

    # Route A: a twisty two-way road that splits into one-way carriageways
    # around a divider and comes back together.
    a = add_nodes(zigzag(1000, 120, 44.1, -73.0))
    north = add_nodes(zigzag(1200, 60, 44.1 + 119 * 0.00012, -73.0))
    south = add_nodes([(1300 + i, (-72.9995, 44.1 + 119 * 0.00012 + (58 - i) * 0.00012)) for i in range(59)])
    b = add_nodes(zigzag(1400, 120, 44.1 + 178 * 0.00012 + 0.00012, -73.0))
    route_a = {'highway': 'tertiary', 'name': 'Route A'}
    ways += [(2000, route_a, a),
             (2001, dict(route_a, oneway='yes'), [a[-1]] + north + [b[0]]),
             (2002, dict(route_a, oneway='yes'), [b[0]] + south + [a[-1]]),
             (2003, route_a, b)]

    # Gravel Track: twisty, filtered out by surface.
    ways.append((3000, {'highway': 'unclassified', 'name': 'Gravel Track', 'surface': 'gravel'},
                 add_nodes(zigzag(3000, 200, 44.2, -73.0))))
    # A twisty driveway, filtered out by service.
    ways.append((3100, {'highway': 'service', 'service': 'driveway'},
                 add_nodes(zigzag(3100, 100, 44.25, -73.0))))
    # Straight Rd: never curvy enough to keep.
    ways.append((4000, {'highway': 'primary', 'name': 'Straight Rd'},
                 add_nodes([(4000 + i, (-72.5, 44.0 + i * 0.001)) for i in range(30)])))
    # Two twisty Main Streets that don't meet.
    ways.append((5000, {'highway': 'residential', 'name': 'Main Street'}, add_nodes(zigzag(5000, 150, 44.3, -73.0))))
    ways.append((5001, {'highway': 'residential', 'name': 'Main Street'}, add_nodes(zigzag(5200, 150, 44.4, -73.0))))
    # Edge Rd: twisty, and uses node 6999, which is outside the extract.
    ways.append((6000, {'highway': 'secondary', 'name': 'Edge Rd'},
                 add_nodes(zigzag(6000, 150, 44.5, -73.0)) + [6999]))
    # Not roads: a cafe and a stream.
    add_nodes([(7000, (-72.0, 44.0))], {7000: {'amenity': 'cafe'}})
    ways.append((7100, {'waterway': 'stream'}, add_nodes([(7100, (-72.1, 44.0)), (7101, (-72.1, 44.01))])))

    w = osmium.SimpleWriter(path)
    for node_id in sorted(nodes):
        location, tags = nodes[node_id]
        w.add_node(Node(id=node_id, location=location, tags=tags))
    for way_id, tags, refs in sorted(ways, key=lambda way: way[0]):
        w.add_way(Way(id=way_id, tags=tags, nodes=refs))
    for relation_id, tags, way_ids in relations:
        w.add_relation(Relation(id=relation_id, tags=tags, members=[('w', way_id, '') for way_id in way_ids]))
    w.close()
    return path

@pytest.fixture(scope='module')
def results(region, tmp_path_factory):
    """The chain's output from each mode, computed once and shared."""
    cache = {}
    work_dir = str(tmp_path_factory.mktemp('work'))
    def result(mode):
        if mode not in cache:
            cache[mode] = post_process(collect(mode, region, work_dir))
        return cache[mode]
    return result

def names(collections):
    return [c['ways'][0]['tags'].get('name') for c in collections]

def test_plain_chain_finds_the_expected_roads(results):
    collections = unpack(results('plain'))
    assert sorted(set(names(collections))) == ['Edge Rd', 'Main Street', 'Route A', 'Twisty Rd']
    assert names(collections).count('Main Street') == 2
    # Sorted by curvature, highest first.
    curvatures = [c['curvature'] for c in collections]
    assert curvatures == sorted(curvatures, reverse=True)
    # The three ways of Twisty Rd are joined through the merged networks,
    # and split only around the traffic signal's squashed curvature.
    twisty = [c for c in collections if names([c]) == ['Twisty Rd']]
    assert {w['id'] for c in twisty for w in c['ways']} == {1000, 1001, 1002}
    assert {c['join_data'] for c in twisty} == {'US:VT 1'}
    # Edge Rd keeps the nodes it has.
    edge = next(c for c in collections if names([c]) == ['Edge Rd'])
    assert 6999 not in edge['ways'][-1]['refs']

@pytest.mark.parametrize('mode', MODES[1:])
def test_mode_gives_the_same_roads(results, mode):
    assert canonical_set(unpack(results(mode))) == canonical_set(unpack(results('plain')))

@pytest.mark.parametrize('mode', MODES)
def test_kml_output(results, mode):
    kml = run([sys.executable, os.path.join(BIN, 'curvature-output-kml'),
               '--min_curvature', '300', '--max_curvature', '20000'], input=results(mode))
    marks = placemarks(kml)
    assert len(marks) >= 5
    if mode != 'plain':
        plain = run([sys.executable, os.path.join(BIN, 'curvature-output-kml'),
                     '--min_curvature', '300', '--max_curvature', '20000'], input=results('plain'))
        assert marks == placemarks(plain)

def run_chain(chain, input_file, tmp_path, *options):
    """Run a processing chain script as a user would, and return its result."""
    if not shutil.which('zip'):
        pytest.skip('needs zip')
    out_dir = tmp_path / 'out'
    temp_dir = tmp_path / 'temp'
    python_dir = tmp_path / 'python'
    for d in (out_dir, temp_dir, python_dir):
        d.mkdir(exist_ok=True)
    # The chain runs the scripts in bin/, which start with
    # '#!/usr/bin/env python3': make that the Python running these tests.
    if not (python_dir / 'python3').exists():
        (python_dir / 'python3').symlink_to(sys.executable)
    env = dict(os.environ, PATH=str(python_dir) + os.pathsep + os.environ.get('PATH', ''))
    return subprocess.run(['bash', str(chain), *options,
                           '-t', str(temp_dir), '-o', str(out_dir), input_file],
                          capture_output=True, cwd=str(tmp_path), env=env)

ADAMS_DEFAULT_SH = os.path.join(ROOT, 'processing_chains', 'adams_default.sh')

def kmz_contents(out_dir):
    contents = {}
    for kmz in os.listdir(out_dir):
        with zipfile.ZipFile(out_dir / kmz) as z:
            contents[kmz] = sorted(z.namelist())
            assert placemarks(z.read('region/doc.kml')), kmz
    return contents

ADAMS_DEFAULT_KMZ = {
    'region.c_300.kmz': ['images/legend.png', 'region/doc.kml'],
    'region.c_1000.kmz': ['images/legend.png', 'region/doc.kml'],
    'region.c_1000.curves.kmz': ['region/doc.kml'],
}

def test_adams_default_processing_chain(region, tmp_path):
    result = run_chain(ADAMS_DEFAULT_SH, region, tmp_path)
    assert result.returncode == 0, result.stderr.decode()
    assert result.stderr == b'', result.stderr.decode()
    assert kmz_contents(tmp_path / 'out') == ADAMS_DEFAULT_KMZ
    # Without -r, the chain removes its temporary files.
    assert os.listdir(tmp_path / 'temp') == []

def test_processing_chain_keeps_and_reuses_temp_files_with_r(region, tmp_path):
    result = run_chain(ADAMS_DEFAULT_SH, region, tmp_path, '-r')
    assert result.returncode == 0, result.stderr.decode()
    intermediate = tmp_path / 'temp' / 'region.msgpack'
    assert os.listdir(tmp_path / 'temp') == ['region.msgpack']
    assert kmz_contents(tmp_path / "out") == ADAMS_DEFAULT_KMZ

    # The next run with -r reads the kept file instead of collecting again.
    for kmz in os.listdir(tmp_path / 'out'):
        os.remove(tmp_path / 'out' / kmz)
    mtime = intermediate.stat().st_mtime_ns
    result = run_chain(ADAMS_DEFAULT_SH, region, tmp_path, '-r', '-v')
    assert result.returncode == 0, result.stderr.decode()
    assert b'Reusing temp files' in result.stdout
    assert intermediate.stat().st_mtime_ns == mtime
    assert kmz_contents(tmp_path / 'out') == ADAMS_DEFAULT_KMZ

def test_processing_chain_stops_when_a_stage_fails(region, tmp_path):
    """A stage that fails in the middle of a pipeline fails the whole chain."""
    # A copy of the source tree whose curvature-pp fails in roll_up_length,
    # well after curvature-collect and before the last stage.
    tree = tmp_path / 'tree'
    (tree / 'processing_chains').mkdir(parents=True)
    (tree / 'bin').mkdir()
    shutil.copy(ADAMS_DEFAULT_SH, tree / 'processing_chains')
    (tree / 'output-master').symlink_to(os.path.join(ROOT, 'output-master'))
    for name in os.listdir(BIN):
        if name != 'curvature-pp':
            (tree / 'bin' / name).symlink_to(os.path.join(BIN, name))
    failing_pp = tree / 'bin' / 'curvature-pp'
    failing_pp.write_text('#!/usr/bin/env bash\n'
                          'if [ "$1" = roll_up_length ]; then echo "broken stage" >&2; exit 3; fi\n'
                          'exec "{}" "$@"\n'.format(os.path.join(BIN, 'curvature-pp')))
    failing_pp.chmod(0o755)

    result = run_chain(tree / 'processing_chains' / 'adams_default.sh', region, tmp_path)
    assert result.returncode != 0
    assert b'broken stage' in result.stderr
    # It stopped before writing any output, and left nothing that -r would reuse.
    assert os.listdir(tmp_path / 'out') == []
    assert not (tmp_path / 'temp' / 'region.msgpack').exists()

    # The next run, reusing temporary files, starts over and succeeds.
    result = run_chain(ADAMS_DEFAULT_SH, region, tmp_path, '-r')
    assert result.returncode == 0, result.stderr.decode()
    assert kmz_contents(tmp_path / 'out') == ADAMS_DEFAULT_KMZ

# A real extract

EXTRACT = os.environ.get('CURVATURE_TEST_EXTRACT')

@pytest.fixture(scope='module')
def extract_results(tmp_path_factory):
    cache = {}
    work_dir = str(tmp_path_factory.mktemp('extract'))
    def result(mode):
        if mode not in cache:
            cache[mode] = post_process(collect(mode, EXTRACT, work_dir))
        return cache[mode]
    return result

@pytest.mark.skipif(not EXTRACT, reason='set CURVATURE_TEST_EXTRACT to an .osm.pbf file')
@pytest.mark.parametrize('mode', ['buckets-jobs', 'prepared-buckets-jobs'])
def test_extract_gives_the_same_roads_in_each_mode(extract_results, mode):
    plain = unpack(extract_results('plain'))
    assert plain, 'the extract has no roads with a curvature of 300 or more'
    assert canonical_set(unpack(extract_results(mode))) == canonical_set(plain)
