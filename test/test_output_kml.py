# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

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
