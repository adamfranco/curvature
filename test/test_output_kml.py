# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import html
import io
import pytest
import xml.etree.ElementTree as ET
from curvature.output import OutputTools, SingleColorKmlOutput, MultiColorKmlOutput, SurfaceKmlOutput

KML = '{http://www.opengis.net/kml/2.2}'

def segment(start, end, length, curvature, level):
    return {'start': start, 'end': end, 'length': length, 'radius': 100,
            'curvature': curvature, 'curvature_level': level}

def collection(curvature=500, highway='tertiary', surface='asphalt', name='Smith & Wesson Rd'):
    tags = {'highway': highway, 'name': name}
    if surface is not None:
        tags['surface'] = surface
    return {'join_type': 'name', 'join_data': name, 'ways': [
        {'id': 10, 'tags': dict(tags), 'refs': [1, 2, 3],
         'segments': [
             segment((44.0, -73.0), (44.1, -73.2), 1000, 0, 0),
             segment((44.1, -73.2), (43.9, -72.9), 1000, curvature, 3),
         ]},
        {'id': 11, 'tags': dict(tags), 'refs': [3, 4],
         'segments': [segment((43.9, -72.9), (44.2, -73.1), 500, 0, 0)]},
    ]}

# OutputTools

def test_output_tools_requires_known_units():
    with pytest.raises(ValueError):
        OutputTools('m')

def test_bounding_box():
    tools = OutputTools('km')
    c = collection()
    assert tools.get_way_max_lat(c['ways'][0]) == 44.1
    assert tools.get_way_min_lon(c['ways'][0]) == -73.2
    assert tools.get_collection_max_lat(c) == 44.2
    assert tools.get_collection_min_lat(c) == 43.9
    assert tools.get_collection_max_lon(c) == -72.9
    assert tools.get_collection_min_lon(c) == -73.2

@pytest.mark.parametrize('highway, surface, expected', [
    ('primary', 'gravel', 'paved'),      # Assumed paved by highway type.
    ('tertiary', 'asphalt', 'paved'),
    ('tertiary', 'gravel', 'unpaved'),
    ('tertiary', None, 'unknown'),
])
def test_collection_paved_style(highway, surface, expected):
    tools = OutputTools('km')
    assert tools.get_collection_paved_style(collection(highway=highway, surface=surface)) == expected

def test_collection_paved_style_custom_lists():
    tools = OutputTools('km', assumed_paved_highways=['tertiary'], paved_surfaces=['gravel'])
    assert tools.get_collection_paved_style(collection(highway='tertiary', surface='dirt')) == 'paved'
    assert tools.get_collection_paved_style(collection(highway='residential', surface='gravel')) == 'paved'

@pytest.mark.parametrize('units, distance', [('km', 'Distance: 2.50 km'), ('mi', 'Distance: 1.55 mi')])
def test_collection_description(units, distance):
    description = OutputTools(units).get_collection_description(collection())
    assert distance in description
    assert 'Curvature: 500.00' in description
    assert 'Type: tertiary' in description
    assert 'Surface: asphalt' in description
    assert 'https://www.openstreetmap.org/way/10' in description
    assert 'select=way10,way11' in description

# level_for_curvature

def test_level_for_curvature():
    kml = SingleColorKmlOutput('km', 300, 4000)
    assert kml.level_for_curvature(299) == 0
    assert kml.level_for_curvature(300) == 1
    levels = [kml.level_for_curvature(c) for c in range(300, 5000, 50)]
    assert levels == sorted(levels)
    assert kml.level_for_curvature(4000) == kml.level_for_curvature(100000) == 506

def test_level_for_curvature_with_no_range():
    kml = SingleColorKmlOutput('km', 300, 300)
    assert kml.level_for_curvature(299) == 0
    assert kml.level_for_curvature(300) == 506
    assert kml.level_for_curvature(1000) == 506

# KML writers

def render(kml, collections):
    f = io.StringIO()
    kml.head(f)
    for c in collections:
        kml.write_collection(f, c)
    kml.foot(f)
    return ET.fromstring(f.getvalue())

def defined_and_used_styles(root):
    defined = {s.get('id') for s in root.iter(KML + 'Style')}
    used = {u.text.lstrip('#') for u in root.iter(KML + 'styleUrl')}
    return defined, used

@pytest.mark.parametrize('make', [
    lambda: SingleColorKmlOutput('mi', 300, 4000),
    lambda: MultiColorKmlOutput('mi'),
    lambda: SurfaceKmlOutput('mi'),
])
def test_kml_is_well_formed_and_styles_resolve(make):
    collections = [collection(curvature=0), collection(curvature=5000, surface='gravel'), collection(surface=None)]
    root = render(make(), collections)
    defined, used = defined_and_used_styles(root)
    assert used, 'no styles were used'
    assert used <= defined, 'styles used but not defined: {}'.format(used - defined)
    names = [n.text for n in root.iter(KML + 'name')]
    assert 'Smith & Wesson Rd' in names
    north = root.find('.//' + KML + 'north')
    assert float(north.text) == 44.2

@pytest.mark.parametrize('make', [
    lambda: SingleColorKmlOutput('mi', 300, 4000),
    lambda: MultiColorKmlOutput('mi'),
    lambda: SurfaceKmlOutput('mi'),
])
@pytest.mark.parametrize('name', [
    'Smith & Wesson Rd',
    'Route <1>',
    'A&amp;B Rd',
    'Bob\'s "Shortcut"',
    'Rue de l\u2019\u00c9glise',
    'End ]]> of CDATA',
])
def test_kml_escapes_road_names(make, name):
    # Road names come from OpenStreetMap, which anyone can edit, so the KML
    # must stay well formed whatever they contain, and show them as written.
    root = render(make(), [collection(name=name)])
    names = [n.text for n in root.iter(KML + 'name')]
    assert name in names
    # The descriptions are HTML, so there the name must be HTML-escaped.
    descriptions = [d.text for d in root.iter(KML + 'description')][1:]
    assert descriptions
    for description in descriptions:
        assert html.escape(name) in description

@pytest.mark.parametrize('make', [
    lambda: SingleColorKmlOutput('mi', 300, 4000),
    lambda: MultiColorKmlOutput('mi'),
    lambda: SurfaceKmlOutput('mi'),
])
def test_kml_descriptions_escape_tag_values(make):
    c = collection(highway='<b>tertiary</b>', surface='<script>alert(1)</script>',
                   name='<img src=x onerror=alert(1)>')
    root = render(make(), [c])
    descriptions = [d.text for d in root.iter(KML + 'description')][1:]
    assert descriptions
    for description in descriptions:
        assert '<script>' not in description
        assert '<img' not in description
        assert '<b>' not in description
        assert html.escape('<script>alert(1)</script>') in description
        assert html.escape('<b>tertiary</b>') in description

def test_cdata_splits_end_markers():
    from curvature.output import KmlOutput
    text = 'a ]]> b ]]]]> c'
    cdata = KmlOutput._cdata(text)
    assert ET.fromstring('<x>' + cdata + '</x>').text == text

def test_single_color_kml_one_line_per_collection():
    root = render(SingleColorKmlOutput('km', 0, 4000), [collection()])
    lines = list(root.iter(KML + 'LineString'))
    assert len(lines) == 1
    coords = lines[0].find(KML + 'coordinates').text.split()
    assert coords == ['-73.000000,44.000000', '-73.200000,44.100000', '-72.900000,43.900000', '-73.100000,44.200000']

def test_multi_color_kml_splits_lines_by_level():
    root = render(MultiColorKmlOutput('km'), [collection()])
    styles = [p.find(KML + 'styleUrl').text for p in root.iter(KML + 'Placemark')]
    assert styles == ['#lineStyle0', '#lineStyle3', '#lineStyle0']

def test_surface_kml_one_placemark_per_way():
    c = collection()
    c['ways'][1]['tags']['surface'] = 'gravel'
    root = render(SurfaceKmlOutput('km'), [c])
    styles = [p.find(KML + 'styleUrl').text for p in root.iter(KML + 'Placemark')]
    assert styles == ['#asphalt', '#gravel']
