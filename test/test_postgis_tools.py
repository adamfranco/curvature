# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import copy
import pytest
from hashlib import sha1
from curvature.output import OutputTools
from curvature.postgis_tools import way_tags, build_segment, should_delete_missing

def collection():
    return {'join_type': 'ref', 'join_data': 'VT 1', 'ways': [
        {'id': 10, 'refs': [1, 2, 3],
         'tags': {'highway': 'primary', 'ref': 'VT 1', 'name': 'Main St', 'surface': 'asphalt', 'maxspeed': '30 mph'},
         'segments': [
             {'start': (44.0, -73.0), 'end': (44.001, -73.0005), 'length': 100, 'curvature': 50},
             {'start': (44.001, -73.0005), 'end': (44.002, -73.0), 'length': 100, 'curvature': 70},
         ]},
        {'id': 11, 'refs': [3, 4],
         'tags': {'highway': 'primary', 'ref': 'VT 1'},
         'segments': [
             {'start': (44.002, -73.0), 'end': (44.0031234567, -73.0012345678), 'length': 150.7, 'curvature': 0},
         ]},
    ]}

@pytest.fixture
def tools():
    return OutputTools('km')

def test_way_tags_defaults():
    assert way_tags({'tags': {}}) == ('', ['', 'unknown', 'unknown', 'unknown'])
    assert way_tags(collection()['ways'][0]) == ('Main St', ['primary', 'asphalt', 'unknown', '30 mph'])

def test_build_segment(tools):
    segment = build_segment(collection(), tools)
    assert segment['id'] == sha1(b'10-1:11-3').hexdigest()
    assert segment['name'] == 'Main St (VT 1)'
    assert segment['curvature'] == 120
    assert segment['length'] == 350
    assert segment['paved'] is True
    # WKT is lon lat, rounded to 6 places, with each way's start then the
    # end of each of its segments.
    assert segment['geom'] == 'LINESTRING(-73.000000 44.000000,-73.000500 44.001000,-73.000000 44.002000,-73.000000 44.002000,-73.001235 44.003123)'

def test_build_segment_skips_unpaved(tools):
    c = collection()
    for way in c['ways']:
        way['tags']['highway'] = 'track'
        way['tags']['surface'] = 'gravel'
    assert build_segment(c, tools) is None

def test_build_segment_unknown_surface_is_kept_as_unpaved_flag(tools):
    c = collection()
    for way in c['ways']:
        way['tags']['highway'] = 'tertiary'
        way['tags'].pop('surface', None)
    segment = build_segment(c, tools)
    assert segment is not None
    assert segment['paved'] is False

def test_build_segment_is_deterministic(tools):
    assert build_segment(collection(), tools) == build_segment(collection(), tools)

def changed(change):
    c = collection()
    change(c)
    return c

@pytest.mark.parametrize('change', [
    pytest.param(lambda c: c['ways'][0]['tags'].update(name='Elm St'), id='way name'),
    pytest.param(lambda c: c['ways'][1]['tags'].update(highway='secondary'), id='highway'),
    pytest.param(lambda c: c['ways'][0]['tags'].update(surface='concrete'), id='surface'),
    pytest.param(lambda c: c['ways'][0]['segments'][0].update(curvature=60), id='curvature'),
    pytest.param(lambda c: c['ways'][0]['segments'][0].update(length=120), id='length'),
    pytest.param(lambda c: c['ways'][1]['segments'][0].update(end=(44.004, -73.001)), id='geometry'),
    pytest.param(lambda c: c.update(join_data='VT 2') or [w['tags'].update(ref='VT 2') for w in c['ways']], id='collection name'),
])
def test_content_hash_changes_with_stored_content(tools, change):
    original = build_segment(collection(), tools)
    updated = build_segment(changed(change), tools)
    assert updated['id'] == original['id']
    assert updated['hash'] != original['hash']

@pytest.mark.parametrize('change', [
    pytest.param(lambda c: c['ways'][0]['tags'].update(smoothness='bad'), id='smoothness'),
    pytest.param(lambda c: c['ways'][0]['tags'].update(maxspeed='50 mph'), id='maxspeed'),
    pytest.param(lambda c: c['ways'][0]['segments'][0].update(curvature=50.4), id='curvature rounding'),
    pytest.param(lambda c: c['ways'][1]['segments'][0].update(end=(44.00312345671, -73.0012345678)), id='sub-6-place geometry'),
])
def test_content_hash_ignores_unstored_detail(tools, change):
    # Changing these must not cause every segment to be rewritten.
    assert build_segment(changed(change), tools) == build_segment(collection(), tools)

def test_id_changes_with_ways(tools):
    original = build_segment(collection(), tools)
    c = collection()
    c['ways'][1]['refs'][0] = 99
    assert build_segment(c, tools)['id'] != original['id']
    c = collection()
    c['ways'].reverse()
    assert build_segment(c, tools)['id'] != original['id']

@pytest.mark.parametrize('total, expected', [(0, False), (1, True), (2, True), (1000, True)])
def test_should_delete_missing(total, expected):
    assert should_delete_missing(total) is expected
