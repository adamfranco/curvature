# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
import pytest
from curvature.post_processors.add_segment_length_and_radius import AddSegmentLengthAndRadius
from copy import copy

@pytest.fixture
def south_union_street(south_union_street_a, south_union_street_b):
    return {'join_type': 'name', 'ways': [south_union_street_a, south_union_street_b]}

@pytest.fixture
def south_union_street_a():
    return {    'id': 24494215,
                'tags': {   'highway': 'tertiary',
                    'name': 'South Union Street',
                    'oneway': 'yes',
                    'surface': 'asphalt'},
                'refs': [204491078, 204491085, 2801588482, 2801784606, 204491091],
                'coords': [   [44.47486310000014, -73.20887729999983],
                    [44.47606690000014, -73.20894139999983],
                    [44.47617410000035, -73.20894919999994],
                    [44.47721230000033, -73.20902129999995],
                    [44.47728820000014, -73.20902659999983]],
                'segments': [
                    # 1st to 2nd
                    {   'start':  [44.47486310000014, -73.20887729999983],
                        'end':    [44.47606690000014, -73.20894139999983]},
                    # 2nd to 3rd
                    {   'start':  [44.47606690000014, -73.20894139999983],
                        'end':    [44.47617410000035, -73.20894919999994]},
                    # 3rd to 4th
                    {   'start':  [44.47617410000035, -73.20894919999994],
                        'end':    [44.47721230000033, -73.20902129999995]},
                    # 4th to 5th
                    {   'start':  [44.47721230000033, -73.20902129999995],
                        'end':    [44.47728820000014, -73.20902659999983]}]
            }

@pytest.fixture
def south_union_street_b():
    return {    'id': 32775263,
                'tags': {   'cycleway': 'lane',
                    'highway': 'tertiary',
                    'name': 'South Union Street',
                    'oneway': 'yes',
                    'surface': 'asphalt'},
                'refs': [   204491091,
                    2801784615,
                    1221533877,
                    204491097,
                    2801784643,
                    204491102,
                    2801784660,
                    2801548045,
                    204437223],
                'coords': [   [44.47728820000014, -73.20902659999983],
                    [44.477370500000326, -73.20903419999996],
                    [44.478012899999946, -73.20909320000007],
                    [44.478329400000135, -73.20911439999983],
                    [44.47902100000032, -73.20917629999997],
                    [44.47909000000013, -73.20918349999984],
                    [44.479153100000325, -73.20918889999996],
                    [44.48046430000036, -73.20930199999994],
                    [44.48055300000012, -73.20930960000047]],
                'segments': [
                    # 1st to 2nd
                    {   'start':  [44.47728820000014, -73.20902659999983],
                        'end':    [44.477370500000326, -73.20903419999996]},
                    # 2nd to 3rd
                    {   'start':  [44.477370500000326, -73.20903419999996],
                        'end':    [44.478012899999946, -73.20909320000007]},
                    # 3rd to 4th
                    {   'start':  [44.478012899999946, -73.20909320000007],
                        'end':    [44.478329400000135, -73.20911439999983]},
                    # 4th to 5th
                    {   'start':  [44.478329400000135, -73.20911439999983],
                        'end':    [44.47902100000032, -73.20917629999997]},
                    # 5th to 6th
                    {   'start':  [44.47902100000032, -73.20917629999997],
                        'end':    [44.47909000000013, -73.20918349999984]},
                    # 6th to 7th
                    {   'start':  [44.47909000000013, -73.20918349999984],
                        'end':    [44.479153100000325, -73.20918889999996]},
                    # 7rd to 8th
                    {   'start':  [44.479153100000325, -73.20918889999996],
                        'end':    [44.48046430000036, -73.20930199999994]},
                    # 8th to 9th
                    {   'start':  [44.48046430000036, -73.20930199999994],
                        'end':    [44.48055300000012, -73.20930960000047]}]
            }

@pytest.fixture
def basic_straight_road():
    return {
        'segments': [
            {
                'start': [0, 0],
                'end': [1, 0],
            },
            {
                'start': [1, 0],
                'end': [2, 0],
            },
            {
                'start': [2, 0],
                'end': [3, 0],
            },
            {
                'start': [3, 0],
                'end': [4, 0],
            },
        ]
    }

@pytest.fixture
def basic_curved_road():
    return {
        'segments': [
            {
                'start': [0.000, 0.000],
                'end': [0.001, 0.000],
            },
            {
                'start': [0.001, 0.000],
                'end': [0.002, 0.000],
            },
            {
                'start': [0.002, 0.000],
                'end': [0.003, 0.001],
            },
            {
                'start': [0.003, 0.001],
                'end': [0.003, 0.002],
            },
            {
                'start': [0.003, 0.002],
                'end': [0.003, 0.003],
            },
            {
                'start': [0.003, 0.003],
                'end': [0.003, 0.004],
            },
        ]
    }

# Expected lengths and radii were computed in 50-digit precision (mpmath) on
# the same sphere of radius 6373000 m, using the same rule: each segment gets
# the smaller circumcircle radius of the two triangles it's part of, and the
# last segment is capped at MAX_RADIUS. A straight stretch has no
# circumcircle, so its radius is at least MAX_RADIUS.

MAX_RADIUS = AddSegmentLengthAndRadius.MAX_RADIUS

def check(segments, expected):
    assert len(segments) == len(expected)
    for segment, (length, radius) in zip(segments, expected):
        assert segment['length'] == pytest.approx(length, rel=1e-9)
        if radius is None:
            assert segment['radius'] >= MAX_RADIUS
        else:
            assert segment['radius'] == pytest.approx(radius, rel=1e-6)

def test_straight_road(basic_straight_road):
    data = [{'ways': [basic_straight_road]}]
    result = list(AddSegmentLengthAndRadius().process(data))
    check(result[0]['ways'][0]['segments'], [
        (111229.83323, None),
        (111229.83323, None),
        (111229.83323, None),
        (111229.83323, MAX_RADIUS),
    ])

def test_curved_road(basic_curved_road):
    data = [{'ways': [basic_curved_road]}]
    result = list(AddSegmentLengthAndRadius().process(data))
    check(result[0]['ways'][0]['segments'], [
        (111.22983323, None),
        (111.22983323, 175.869808498),
        (157.302738618, 175.869808305),
        (111.229833077, 175.869808305),
        (111.229833077, None),
        (111.229833077, MAX_RADIUS),
    ])

def test_add_to_a(south_union_street_a):
    data = [{'ways': [south_union_street_a]}]
    result = list(AddSegmentLengthAndRadius().process(data))
    check(result[0]['ways'][0]['segments'], [
        # Only one triangle for the first segment.
        (133.995088521, 5251.74884429),
        (11.9398976838, 5251.74884429),
        (115.62050495, 27029.7154691),
        # The last segment is capped.
        (8.4528169284, MAX_RADIUS),
    ])

def test_add_segments_to_both(south_union_street):
    data = [south_union_street]
    result = list(AddSegmentLengthAndRadius().process(data))
    # The radii run across the join between the two ways, so the last segment
    # of A and the first of B share a triangle instead of being capped.
    check(result[0]['ways'][0]['segments'], [
        (133.995088521, 5251.74884429),
        (11.9398976838, 5251.74884429),
        (115.62050495, 27029.7154691),
        (8.4528169284, 550.434544405),
    ])
    check(result[0]['ways'][1]['segments'], [
        (9.17406571769, 550.434544405),
        (71.6073089745, 3021.50595325),
        (35.2444260077, 3021.50595325),
        (77.0832556302, 3506.550504),
        (7.69610082254, 552.399676278),
        (7.03167444507, 552.399676278),
        (146.120501808, 159269.930314),
        (9.88450509848, MAX_RADIUS),
    ])
