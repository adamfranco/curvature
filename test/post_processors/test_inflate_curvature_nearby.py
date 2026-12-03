# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, os.path.dirname(__file__))

from curvature.post_processors.inflate_curvature_near_tagged_nodes import InflateCurvatureNearTaggedNodes
from curvature.post_processors.inflate_curvature_near_way_tag_change import InflateCurvatureNearWayTagChange
from inflate_fixtures import straight_collection, curvatures, levels

# Each way has three 10m segments. Refs 1-4 are on the first way, 4-7 on the
# second, and so on.

def test_inflate_near_tagged_node_in_middle_of_way():
    c = straight_collection([{'highway': 'primary'}, {'highway': 'primary'}],
                            nodes={2: {'highway': 'stop'}})
    pp = InflateCurvatureNearTaggedNodes(curvature=1, tag='highway', values=['stop'], distance=5)
    result = list(pp.process(iter([c])))[0]
    # The node is the end of the first segment and the start of the second.
    # Both segments touch it, so both are inflated, but only once.
    assert curvatures(result) == [[1, 1, 0], [0, 0, 0]]
    assert levels(result) == [[1, 1, 0], [0, 0, 0]]

def test_inflate_near_tagged_node_reaches_across_ways():
    c = straight_collection([{'highway': 'primary'}, {'highway': 'primary'}],
                            nodes={4: {'highway': 'stop'}})
    pp = InflateCurvatureNearTaggedNodes(curvature=1, tag='highway', values=['stop'], distance=15)
    result = list(pp.process(iter([c])))[0]
    # 15m either side of the node reaches into a second segment each way.
    # The node is in both ways, but each segment is still inflated once.
    assert curvatures(result) == [[0, 1, 1], [1, 1, 0]]

def test_inflate_near_separate_tagged_nodes_adds_up():
    c = straight_collection([{'highway': 'primary'}],
                            nodes={2: {'highway': 'stop'}, 3: {'highway': 'stop'}})
    pp = InflateCurvatureNearTaggedNodes(curvature=1, tag='highway', distance=5)
    result = list(pp.process(iter([c])))[0]
    # The middle segment is near both nodes, so it is inflated for each.
    assert curvatures(result) == [[1, 2, 1]]

def test_inflate_near_tagged_node_counts_each_appearance():
    # A road that loops back through the same node passes it twice.
    c = straight_collection([{'highway': 'primary'}, {'highway': 'primary'}],
                            nodes={2: {'highway': 'stop'}})
    # Make node 6, between the second way's last two segments, node 2 again.
    segments = c['ways'][1]['segments']
    segments[1]['end'] = segments[1]['end'][:2] + (2,)
    segments[2]['start'] = segments[2]['start'][:2] + (2,)
    c['ways'][1]['nodes'][2] = {'tags': {'highway': 'stop'}}
    pp = InflateCurvatureNearTaggedNodes(curvature=1, tag='highway', distance=0)
    result = list(pp.process(iter([c])))[0]
    assert curvatures(result) == [[1, 1, 0], [0, 1, 1]]

def test_inflate_near_tagged_node_stops_at_collection_ends():
    c = straight_collection([{'highway': 'primary'}], nodes={1: {'highway': 'stop'}})
    pp = InflateCurvatureNearTaggedNodes(curvature=1, tag='highway', distance=1000)
    result = list(pp.process(iter([c])))[0]
    assert curvatures(result) == [[1, 1, 1]]

def test_inflate_near_tagged_node_caps_level_at_4():
    c = straight_collection([{'highway': 'primary'}], nodes={2: {'highway': 'stop'}})
    c['ways'][0]['segments'][0]['curvature_level'] = 4
    pp = InflateCurvatureNearTaggedNodes(curvature=1, tag='highway', distance=0)
    result = list(pp.process(iter([c])))[0]
    # With no distance, each segment touching the node is inflated once.
    assert levels(result) == [[4, 1, 0]]

def test_inflate_near_tagged_node_ignores_other_values():
    c = straight_collection([{'highway': 'primary'}], nodes={2: {'highway': 'crossing'}})
    pp = InflateCurvatureNearTaggedNodes.parse(['--tag', 'highway', '--values', 'stop,give_way', '--distance', '30'])
    result = list(pp.process(iter([c])))[0]
    assert curvatures(result) == [[0, 0, 0]]

def test_inflate_near_tagged_node_any_value():
    c = straight_collection([{'highway': 'primary'}], nodes={2: {'highway': 'crossing'}})
    pp = InflateCurvatureNearTaggedNodes.parse(['--tag', 'highway', '--distance', '0', '--curvature', '5'])
    result = list(pp.process(iter([c])))[0]
    assert curvatures(result) == [[5, 5, 0]]

def tag_change_collection():
    return straight_collection([
        {'highway': 'primary', 'bridge': 'yes'},
        {'highway': 'primary', 'bridge': 'no'},
        {'highway': 'primary'},
        {'highway': 'primary', 'bridge': 'viaduct'},
    ])

def test_inflate_near_way_tag_change_without_value_options():
    # Neither --only-values nor --ignored-values used to raise a TypeError.
    pp = InflateCurvatureNearWayTagChange.parse(['--tag', 'bridge', '--distance', '5'])
    result = list(pp.process(iter([tag_change_collection()])))[0]
    # yes -> no -> (none) -> viaduct are all changes.
    assert curvatures(result) == [[0, 0, 1], [1, 0, 1], [1, 0, 1], [1, 0, 0]]

def test_inflate_near_way_tag_change_ignored_values():
    pp = InflateCurvatureNearWayTagChange.parse(['--tag', 'bridge', '--ignored-values', 'no', '--distance', '5'])
    result = list(pp.process(iter([tag_change_collection()])))[0]
    # "no" counts as no bridge, so the changes are yes -> no and (none) -> viaduct.
    assert curvatures(result) == [[0, 0, 1], [1, 0, 0], [0, 0, 1], [1, 0, 0]]

def test_inflate_near_way_tag_change_only_values():
    pp = InflateCurvatureNearWayTagChange.parse(['--tag', 'bridge', '--only-values', 'viaduct', '--distance', '15', '--curvature', '3'])
    result = list(pp.process(iter([tag_change_collection()])))[0]
    assert curvatures(result) == [[0, 0, 0], [0, 0, 0], [0, 3, 3], [3, 3, 0]]

def test_inflate_near_way_tag_change_no_change():
    c = straight_collection([{'highway': 'primary'}, {'highway': 'primary'}])
    pp = InflateCurvatureNearWayTagChange(tag='bridge', distance=100)
    result = list(pp.process(iter([c])))[0]
    assert curvatures(result) == [[0, 0, 0], [0, 0, 0]]
