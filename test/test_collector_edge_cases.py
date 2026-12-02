# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from collections import namedtuple
from osmium import SimpleWriter
from curvature.collector import WayCollector

MockOSMWay = namedtuple('MockOSMWay', 'id, tags, nodes')
MockOSMNode = namedtuple('MockOSMNode', 'id, location, tags')

def write_osm(path, nodes, ways):
    path = str(path) + '.osm'
    f = SimpleWriter(path)
    for node_id, location, tags in nodes:
        f.add_node(MockOSMNode(node_id, location, tags or {}))
    for way_id, tags, refs in ways:
        f.add_way(MockOSMWay(way_id, tags, refs))
    f.close()
    return path

def collect(path):
    collections = []
    WayCollector().parse(path, callback=collections.append)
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
