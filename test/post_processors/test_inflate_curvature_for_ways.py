# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, os.path.dirname(__file__))

import pytest
from curvature.post_processors.inflate_curvature_for_ways import InflateCurvatureForWays
from curvature.post_processors.inflate_curvature_for_tagged_ways import InflateCurvatureForTaggedWays
from inflate_fixtures import straight_collection, curvatures, levels

def collection():
    c = straight_collection([
        {'highway': 'primary'},
        {'highway': 'primary', 'junction': 'roundabout'},
        {'highway': 'primary', 'junction': 'circular'},
    ])
    c['ways'][1]['curvature'] = 5
    c['ways'][1]['segments'][0]['curvature_level'] = 4
    return c

def test_inflate_curvature_for_ways_inflates_only_matching_ways():
    pp = InflateCurvatureForWays(10, 'TagAndValueRegex("^junction$", "^roundabout$")')
    result = list(pp.process(iter([collection()])))[0]
    assert curvatures(result) == [[0, 0, 0], [10, 10, 10], [0, 0, 0]]
    # Levels go up by one, but never past 4.
    assert levels(result) == [[0, 0, 0], [4, 1, 1], [0, 0, 0]]
    # Way totals gain what their segments gained, added to any existing total.
    assert 'curvature' not in result['ways'][0]
    assert result['ways'][1]['curvature'] == 35

def test_inflate_curvature_for_ways_sets_way_total_when_missing():
    pp = InflateCurvatureForWays(2, 'TagEquals("junction", "circular")')
    result = list(pp.process(iter([collection()])))[0]
    assert result['ways'][2]['curvature'] == 6

def test_inflate_curvature_for_ways_sets_segment_curvature_when_missing():
    c = collection()
    del c['ways'][2]['segments'][0]['curvature']
    pp = InflateCurvatureForWays(2, 'TagEquals("junction", "circular")')
    result = list(pp.process(iter([c])))[0]
    assert curvatures(result)[2] == [2, 2, 2]

def test_inflate_curvature_for_ways_rejects_non_matchers():
    with pytest.raises(ValueError):
        InflateCurvatureForWays(1, '"not a matcher"')

def test_inflate_curvature_for_ways_parse():
    pp = InflateCurvatureForWays.parse(['--curvature', '7', '--match', 'Id(101)'])
    result = list(pp.process(iter([collection()])))[0]
    assert curvatures(result) == [[0, 0, 0], [7, 7, 7], [0, 0, 0]]

def test_inflate_curvature_for_tagged_ways_with_values():
    pp = InflateCurvatureForTaggedWays(3, 'junction', ['roundabout'])
    result = list(pp.process(iter([collection()])))[0]
    assert curvatures(result) == [[0, 0, 0], [3, 3, 3], [0, 0, 0]]
    assert result['ways'][1]['curvature'] == 14

def test_inflate_curvature_for_tagged_ways_any_value():
    pp = InflateCurvatureForTaggedWays.parse(['--tag', 'junction', '--curvature', '1'])
    result = list(pp.process(iter([collection()])))[0]
    assert curvatures(result) == [[0, 0, 0], [1, 1, 1], [1, 1, 1]]

def test_inflate_curvature_for_tagged_ways_parse_values():
    pp = InflateCurvatureForTaggedWays.parse(['--tag', 'junction', '--values', 'circular,jughandle'])
    result = list(pp.process(iter([collection()])))[0]
    assert curvatures(result) == [[0, 0, 0], [0, 0, 0], [1, 1, 1]]
