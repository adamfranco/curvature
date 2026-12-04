# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from collections import namedtuple
from osmium import SimpleWriter
from curvature.collector import WayCollector

MockOSMWay = namedtuple('MockOSMWay', 'id, tags, nodes')
MockOSMNode = namedtuple('MockOSMNode', 'id, location, tags')
MockOSMRelation = namedtuple('MockOSMRelation', 'id, tags, members')

def write_osm(path, nodes, ways, relations=()):
    path = str(path) + '.osm'
    f = SimpleWriter(path)
    for node_id, location, tags in nodes:
        f.add_node(MockOSMNode(node_id, location, tags or {}))
    for way_id, tags, refs in ways:
        f.add_way(MockOSMWay(way_id, tags, refs))
    for relation_id, tags, way_ids in relations:
        f.add_relation(MockOSMRelation(relation_id, tags, [('w', w, '') for w in way_ids]))
    f.close()
    return path

def collect(path, merge_networks=None):
    collections = []
    collector = WayCollector()
    if merge_networks:
        collector.merge_networks = merge_networks
    collector.parse(path, callback=collections.append)
    return collections

def line_of_nodes(first_id, count, tags_by_id=None):
    tags_by_id = tags_by_id or {}
    # osmium takes locations as (lon, lat).
    return [(i, (-73.0 - i / 10000, 43.7 + i / 10000), tags_by_id.get(i))
            for i in range(first_id, first_id + count)]

# way_sort_key

def way(way_id, **tags):
    tags.setdefault('highway', 'primary')
    return {'id': way_id, 'tags': tags}

def test_way_sort_key_orders_by_highway_class():
    collector = WayCollector()
    classes = ['motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'service']
    keys = [collector.way_sort_key(way(1, highway=h)) for h in classes]
    assert keys == sorted(keys)

def test_way_sort_key_orders_by_group():
    collector = WayCollector()
    ordered = [
        way(9),                                             # two-way road
        way(8, oneway='yes'),                               # one-way road
        way(7, highway='primary_link'),                     # two-way link
        way(6, highway='primary_link', oneway='yes'),       # one-way link
        way(5, junction='jughandle'),                       # two-way junction
        way(4, junction='jughandle', oneway='no'),          # two-way junction
        way(3, junction='jughandle', oneway='yes'),         # one-way junction
        way(2, junction='roundabout'),                      # roundabout
        way(1, junction='circular'),                        # roundabout
    ]
    keys = [collector.way_sort_key(w) for w in ordered]
    assert [k[0] for k in keys] == ['a', 'b', 'c', 'd', 'x', 'x', 'y', 'z', 'z']

def test_way_sort_key_breaks_ties_by_id():
    collector = WayCollector()
    assert collector.way_sort_key(way(2)) < collector.way_sort_key(way(10))

# Parsing

@pytest.mark.parametrize('ref_tag', ['ref', 'official_ref', 'admin_ref', 'highway_ref', 'highway_authority_ref'])
def test_collector_joins_ways_by_each_ref_tag(tmp_path, ref_tag):
    nodes = line_of_nodes(1, 5)
    ways = [
        (100, {'highway': 'primary', ref_tag: 'VT 1'}, [1, 2, 3]),
        (101, {'highway': 'primary', ref_tag: 'VT 1'}, [3, 4, 5]),
    ]
    collections = collect(write_osm(tmp_path / ref_tag, nodes, ways))
    assert len(collections) == 1
    assert collections[0]['join_type'] == 'ref'
    assert collections[0]['join_data'] == 'VT 1'
    assert [w['id'] for w in collections[0]['ways']] == [100, 101]

def test_collector_puts_ways_on_each_of_several_refs(tmp_path):
    nodes = line_of_nodes(1, 3)
    ways = [(100, {'highway': 'primary', 'ref': 'US 2;VT 100'}, [1, 2, 3])]
    collections = collect(write_osm(tmp_path / 'multi_ref', nodes, ways))
    assert sorted(c['join_data'] for c in collections) == ['US 2', 'VT 100']

def test_collector_keeps_unnamed_ways_alone(tmp_path):
    nodes = line_of_nodes(1, 5)
    ways = [
        (100, {'highway': 'service'}, [1, 2, 3]),
        (101, {'highway': 'service'}, [3, 4, 5]),
    ]
    collections = collect(write_osm(tmp_path / 'unnamed', nodes, ways))
    assert len(collections) == 2
    assert all(c['join_type'] == 'none' for c in collections)

def test_collector_filters_highway_types(tmp_path):
    nodes = line_of_nodes(1, 4)
    ways = [
        (100, {'highway': 'primary', 'name': 'A'}, [1, 2]),
        (101, {'highway': 'footway', 'name': 'B'}, [3, 4]),
        (102, {'building': 'yes'}, [1, 3]),
    ]
    path = write_osm(tmp_path / 'filtered', nodes, ways)
    collector = WayCollector()
    collector.roads = ['primary']
    collections = []
    collector.parse(path, callback=collections.append)
    assert [w['id'] for c in collections for w in c['ways']] == [100]

def test_collector_skips_nodes_without_locations(tmp_path):
    # Node 3 is referenced but missing from the file, so it has no location.
    nodes = [n for n in line_of_nodes(1, 5, {4: {'highway': 'stop'}}) if n[0] != 3]
    ways = [(100, {'highway': 'primary', 'name': 'A'}, [1, 2, 3, 4, 5])]
    collections = collect(write_osm(tmp_path / 'missing_node', nodes, ways))
    w = collections[0]['ways'][0]
    assert w['refs'] == [1, 2, 4, 5]
    assert len(w['coords']) == len(w['refs'])
    # The tagged node's ref is attached to its own coords, not a neighbour's.
    assert w['coords'][2][2] == 4
    assert w['coords'][2][:2] == pytest.approx((43.7004, -73.0004))
    assert 4 in w['nodes']

def test_collector_skips_ways_left_without_two_locations(tmp_path):
    nodes = line_of_nodes(1, 1)
    ways = [(100, {'highway': 'primary', 'name': 'A'}, [1, 2, 3])]
    assert collect(write_osm(tmp_path / 'mostly_missing', nodes, ways)) == []

def test_collector_skips_single_point_ways(tmp_path):
    nodes = line_of_nodes(1, 3)
    ways = [
        (100, {'highway': 'primary', 'name': 'A'}, [1]),
        (101, {'highway': 'primary', 'name': 'B'}, [2, 3]),
    ]
    collections = collect(write_osm(tmp_path / 'single_point', nodes, ways))
    assert [w['id'] for c in collections for w in c['ways']] == [101]

# Route relations

def road_route(network, ref):
    return {'type': 'route', 'route': 'road', 'network': network, 'ref': ref}

ROAD_ROUTE = road_route('US:VT', '100')

def test_collector_joins_ways_by_route_relation(tmp_path):
    # The ref and name change along the route, but the relation holds it together.
    nodes = line_of_nodes(1, 7)
    ways = [
        (100, {'highway': 'primary', 'ref': 'VT 100'}, [1, 2, 3]),
        (101, {'highway': 'primary', 'name': 'Main Street'}, [3, 4, 5]),
        (102, {'highway': 'primary'}, [5, 6, 7]),
    ]
    relations = [(900, ROAD_ROUTE, [100, 101, 102])]
    collections = collect(write_osm(tmp_path / 'relation', nodes, ways, relations))
    assert len(collections) == 1
    assert collections[0]['join_type'] == 'relation'
    assert collections[0]['join_data'] == 'US:VT 100'
    assert [w['id'] for w in collections[0]['ways']] == [100, 101, 102]

def test_collector_prefers_route_relation_over_ref(tmp_path):
    nodes = line_of_nodes(1, 7)
    ways = [
        (100, {'highway': 'primary', 'ref': 'VT 100'}, [1, 2, 3]),
        (101, {'highway': 'primary', 'ref': 'VT 100'}, [3, 4, 5]),
        (102, {'highway': 'primary', 'ref': 'VT 100'}, [5, 6, 7]),
    ]
    relations = [(900, ROAD_ROUTE, [100, 101])]
    collections = collect(write_osm(tmp_path / 'relation_priority', nodes, ways, relations))
    by_type = {c['join_type']: [w['id'] for w in c['ways']] for c in collections}
    assert by_type == {'relation': [100, 101], 'ref': [102]}

def test_collector_puts_ways_on_each_of_several_relations(tmp_path):
    nodes = line_of_nodes(1, 3)
    ways = [(100, {'highway': 'primary', 'ref': 'US 2;VT 100'}, [1, 2, 3])]
    relations = [
        (900, ROAD_ROUTE, [100]),
        (901, road_route('US:US', '2'), [100]),
    ]
    collections = collect(write_osm(tmp_path / 'multi_relation', nodes, ways, relations))
    assert all(c['join_type'] == 'relation' for c in collections)
    assert sorted(c['join_data'] for c in collections) == ['US:US 2', 'US:VT 100']

def test_collector_joins_relations_sharing_a_network_and_ref(tmp_path):
    # One relation per state, with the ways' own refs differing across the line.
    nodes = line_of_nodes(1, 5)
    ways = [
        (100, {'highway': 'primary', 'ref': 'US 2'}, [1, 2, 3]),
        (101, {'highway': 'primary', 'ref': 'US-2'}, [3, 4, 5]),
    ]
    relations = [
        (900, road_route('US:US', '2'), [100]),
        (901, road_route('US:US', '2'), [101]),
    ]
    collections = collect(write_osm(tmp_path / 'shared_ref', nodes, ways, relations))
    assert len(collections) == 1
    assert collections[0]['join_type'] == 'relation'
    assert collections[0]['join_data'] == 'US:US 2'
    assert [w['id'] for w in collections[0]['ways']] == [100, 101]

def test_collector_keeps_apart_relations_in_different_networks(tmp_path):
    nodes = line_of_nodes(1, 5)
    ways = [
        (100, {'highway': 'primary'}, [1, 2, 3]),
        (101, {'highway': 'primary'}, [3, 4, 5]),
    ]
    relations = [
        (900, road_route('US:US', '2'), [100]),
        (901, road_route('US:VT', '2'), [101]),
    ]
    collections = collect(write_osm(tmp_path / 'networks', nodes, ways, relations))
    assert sorted((c['join_data'], [w['id'] for w in c['ways']]) for c in collections) == [
        ('US:US 2', [100]),
        ('US:VT 2', [101]),
    ]

def test_collector_joins_relations_in_merged_networks(tmp_path):
    # A state route whose middle section is town-maintained.
    nodes = line_of_nodes(1, 7)
    ways = [
        (100, {'highway': 'secondary'}, [1, 2, 3]),
        (101, {'highway': 'secondary'}, [3, 4, 5]),
        (102, {'highway': 'secondary'}, [5, 6, 7]),
    ]
    relations = [
        (900, road_route('US:VT', '140'), [100, 102]),
        (901, road_route('US:VT:Town', '140'), [101]),
    ]
    collections = collect(write_osm(tmp_path / 'merged', nodes, ways, relations),
                          merge_networks={'US:VT:Town': 'US:VT'})
    assert len(collections) == 1
    assert collections[0]['join_type'] == 'relation'
    assert collections[0]['join_data'] == 'US:VT 140'
    assert [w['id'] for w in collections[0]['ways']] == [100, 101, 102]

def test_collector_keeps_apart_networks_not_merged(tmp_path):
    # Merging one network into another leaves other networks with that ref alone.
    nodes = line_of_nodes(1, 7)
    ways = [
        (100, {'highway': 'secondary'}, [1, 2, 3]),
        (101, {'highway': 'secondary'}, [3, 4, 5]),
        (102, {'highway': 'secondary'}, [5, 6, 7]),
    ]
    relations = [
        (900, road_route('US:VT', '140'), [100]),
        (901, road_route('US:VT:Town', '140'), [101]),
        (902, road_route('CA:QC:R', '140'), [102]),
    ]
    collections = collect(write_osm(tmp_path / 'not_merged', nodes, ways, relations),
                          merge_networks={'US:VT:Town': 'US:VT'})
    assert sorted((c['join_data'], [w['id'] for w in c['ways']]) for c in collections) == [
        ('CA:QC:R 140', [102]),
        ('US:VT 140', [100, 101]),
    ]

def test_collector_keeps_networks_apart_by_default(tmp_path):
    nodes = line_of_nodes(1, 5)
    ways = [
        (100, {'highway': 'secondary'}, [1, 2, 3]),
        (101, {'highway': 'secondary'}, [3, 4, 5]),
    ]
    relations = [
        (900, road_route('US:VT', '140'), [100]),
        (901, road_route('US:VT:Town', '140'), [101]),
    ]
    collections = collect(write_osm(tmp_path / 'default', nodes, ways, relations))
    assert sorted(c['join_data'] for c in collections) == ['US:VT 140', 'US:VT:Town 140']

def test_collector_joins_relation_without_network_on_its_ref(tmp_path):
    nodes = line_of_nodes(1, 5)
    ways = [
        (100, {'highway': 'primary'}, [1, 2, 3]),
        (101, {'highway': 'primary'}, [3, 4, 5]),
    ]
    relations = [
        (900, {'type': 'route', 'route': 'road', 'ref': 'A1'}, [100]),
        (901, {'type': 'route', 'route': 'road', 'ref': 'A1'}, [101]),
    ]
    collections = collect(write_osm(tmp_path / 'no_network', nodes, ways, relations))
    assert len(collections) == 1
    assert collections[0]['join_data'] == 'A1'

def test_collector_ignores_relations_without_ref(tmp_path):
    # A byway overlapping a numbered route doesn't add a second copy of its ways.
    nodes = line_of_nodes(1, 7)
    ways = [
        (100, {'highway': 'primary', 'ref': 'VT 100'}, [1, 2, 3]),
        (101, {'highway': 'primary', 'ref': 'VT 100'}, [3, 4, 5]),
        (102, {'highway': 'primary', 'name': 'Main Street'}, [5, 6, 7]),
    ]
    relations = [
        (900, ROAD_ROUTE, [100, 101]),
        (901, {'type': 'route', 'route': 'road', 'network': 'US:VT:byway', 'name': 'Byway'}, [100, 101, 102]),
    ]
    collections = collect(write_osm(tmp_path / 'no_ref', nodes, ways, relations))
    assert sorted((c['join_type'], c['join_data'], [w['id'] for w in c['ways']]) for c in collections) == [
        ('name', 'Main Street', [102]),
        ('relation', 'US:VT 100', [100, 101]),
    ]

@pytest.mark.parametrize('tags', [
    {'type': 'route', 'route': 'bicycle'},
    {'type': 'route_master', 'route_master': 'road'},
    {'type': 'boundary'},
])
def test_collector_ignores_other_relations(tmp_path, tags):
    nodes = line_of_nodes(1, 5)
    ways = [
        (100, {'highway': 'primary', 'name': 'A'}, [1, 2, 3]),
        (101, {'highway': 'primary', 'name': 'A'}, [3, 4, 5]),
    ]
    relations = [(900, tags, [100])]
    collections = collect(write_osm(tmp_path / 'other_relation', nodes, ways, relations))
    assert len(collections) == 1
    assert collections[0]['join_type'] == 'name'
    assert [w['id'] for w in collections[0]['ways']] == [100, 101]

# Endpoint components

def component_ids(ways):
    return sorted(sorted(w['id'] for w in c) for c in WayCollector.endpoint_components(ways))

def refs_way(way_id, refs):
    return {'id': way_id, 'refs': refs}

def test_endpoint_components_groups_ways_through_shared_endpoints():
    # 100 and 102 only share endpoints with 101, but all three are one component.
    ways = [refs_way(100, [1, 2, 3]), refs_way(102, [5, 6, 7]), refs_way(101, [5, 4, 3])]
    assert component_ids(ways) == [[100, 101, 102]]

def test_endpoint_components_keeps_unconnected_ways_apart():
    ways = [refs_way(100, [1, 2, 3]), refs_way(101, [3, 4]), refs_way(200, [10, 11, 12])]
    assert component_ids(ways) == [[100, 101], [200]]

def test_endpoint_components_ignores_nodes_in_the_middle_of_ways():
    # 101 ends at node 2, which is in the middle of 100, so they are never joined.
    ways = [refs_way(100, [1, 2, 3]), refs_way(101, [2, 20])]
    assert component_ids(ways) == [[100], [101]]

def test_endpoint_components_keeps_a_divided_section_together():
    # A single carriageway splits into two one-way carriageways and rejoins.
    ways = [
        refs_way(100, [1, 2]),
        refs_way(101, [2, 3, 4]),
        refs_way(102, [4, 5, 2]),
        refs_way(103, [4, 6]),
    ]
    assert component_ids(ways) == [[100, 101, 102, 103]]

def test_endpoint_components_handles_closed_ways():
    ways = [refs_way(100, [1, 2, 3, 1]), refs_way(101, [1, 4]), refs_way(102, [7, 8, 9, 7])]
    assert component_ids(ways) == [[100, 101], [102]]

def test_collector_joins_unconnected_ways_with_one_name_separately(tmp_path):
    nodes = line_of_nodes(1, 5) + line_of_nodes(11, 5)
    ways = [
        (100, {'highway': 'residential', 'name': 'Main Street'}, [1, 2, 3]),
        (200, {'highway': 'residential', 'name': 'Main Street'}, [13, 14, 15]),
        (101, {'highway': 'residential', 'name': 'Main Street'}, [5, 4, 3]),
        (201, {'highway': 'residential', 'name': 'Main Street'}, [11, 12, 13]),
    ]
    collections = collect(write_osm(tmp_path / 'two_main_streets', nodes, ways))
    assert sorted([w['id'] for w in c['ways']] for c in collections) == [[100, 101], [201, 200]]

def test_collector_joins_through_a_divided_section(tmp_path):
    # Two-way 100 splits at node 2 into one-way 101 (north) and 102 (south),
    # which meet again at node 4 and continue as two-way 103.
    nodes = line_of_nodes(1, 6)
    road = {'highway': 'primary', 'name': 'Route A'}
    oneway = dict(road, oneway='yes')
    ways = [
        (100, road, [1, 2]),
        (101, oneway, [2, 3, 4]),
        (102, oneway, [4, 5, 2]),
        (103, road, [4, 6]),
    ]
    collections = collect(write_osm(tmp_path / 'divided', nodes, ways))
    assert sorted([w['id'] for w in c['ways']] for c in collections) == [[100, 101, 103], [102]]
