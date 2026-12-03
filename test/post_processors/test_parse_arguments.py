# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

import copy
import importlib
import pkgutil
import pytest
import curvature.post_processors
from curvature.post_processors.add_segments import AddSegments
from curvature.post_processors.add_segment_length_and_radius import AddSegmentLengthAndRadius
from curvature.post_processors.add_segment_curvature import AddSegmentCurvature
from curvature.post_processors.roll_up_length import RollUpLength
from curvature.post_processors.roll_up_curvature import RollUpCurvature

# Arguments for each post-processor, as curvature-pp would be given them,
# mostly taken from the processing chains. Every post-processor must have an
# entry here.
ARGUMENTS = {
    'add_segments': [[]],
    'add_segment_length_and_radius': [[]],
    'add_segment_curvature': [[], ['--l1maxr', '4000', '--l4weight', '2.5']],
    'filter_collections_by_curvature': [['--min', '300'], ['--max', '1']],
    'filter_collections_by_length': [['--min', '450'], ['--max', '10000']],
    'filter_collections_by_num_ways': [['--min', '2'], ['--max', '5']],
    'filter_only_ways_with_tag': [['--tag', 'highway', '--values', 'primary,secondary'],
                                  ['--tag', 'surface', '--values', 'asphalt', '--include_ways_missing_tag']],
    'filter_out_ways': [['--match', 'And(TagEquals("highway", "service"), Or(TagEquals("access", "private"), TagEquals("vehicle", "private")))']],
    'filter_out_ways_with_tag': [['--tag', 'surface', '--values', 'unpaved,dirt,gravel']],
    'filter_segment_deflections': [[]],
    'filter_segments_by_radius': [['--min', '10'], ['--max', '100']],
    'head': [['-n', '2']],
    'inflate_curvature_for_tagged_ways': [['--curvature=999', '--tag', 'traffic_calming']],
    'inflate_curvature_for_ways': [['--curvature=999', '--match', 'TagAndValueRegex("^parking:lane:(both|left|right)", "parallel|diagonal|perpendicular|marked")']],
    'inflate_curvature_near_tagged_nodes': [['--curvature=999', '--tag', 'highway', '--values', 'stop,give_way', '--distance', '30'],
                                            ['--curvature=999', '--tag', 'barrier', '--distance', '30']],
    'inflate_curvature_near_way_tag_change': [['--curvature=999', '--tag', 'junction', '--only-values', 'roundabout,circular', '--distance', '30'],
                                              ['--curvature=999', '--tag', 'oneway', '--ignored-values', 'no', '--distance', '30'],
                                              ['--tag', 'bridge', '--distance', '30']],
    'remove_way_properties': [['--properties', 'refs,coords']],
    'roll_up_curvature': [[]],
    'roll_up_length': [[]],
    'sort_collections_by_sum': [['--key', 'curvature', '--direction', 'DESC'], ['--key', 'length', '--direction', 'ASC']],
    'split_collections_on_straight_segments': [['--length', '300']],
    'split_collections_on_tag': [['--tag', 'highway', '--group', 'primary,secondary'],
                                 ['--tag', 'highway', '--group', 'primary', '--exclude_ways_missing_tag']],
    'squash_curvature_for_tagged_ways': [['--tag', 'junction', '--values', 'roundabout,circular'], ['--tag', 'traffic_calming']],
    'squash_curvature_for_ways': [['--match', 'TagAndValueRegex("^parking:lane:(both|left|right)", "parallel")']],
    'squash_curvature_near_tagged_nodes': [['--tag', 'highway', '--values', 'stop,give_way', '--distance', '30'],
                                           ['--tag', 'barrier', '--distance', '30']],
    'squash_curvature_near_way_tag_change': [['--tag', 'junction', '--only-values', 'roundabout,circular', '--distance', '30'],
                                             ['--tag', 'oneway', '--ignored-values', 'no', '--distance', '30'],
                                             ['--tag', 'bridge', '--distance', '30']],
    'validate': [[]],
}

MODULES = sorted(m.name for m in pkgutil.iter_modules(curvature.post_processors.__path__))

def processor_class(module_name):
    # The same mapping from module to class name that bin/curvature-pp uses.
    class_name = ''.join(map(str.capitalize, module_name.split('_')))
    return getattr(importlib.import_module('curvature.post_processors.' + module_name), class_name)

def raw_collections():
    """Two collections as they come from curvature-collect: a winding road of
    three ways with a stop sign, a bridge and a roundabout, and a short
    straight service road."""
    lat, lon = 44.0, -73.0
    coords = []
    for i in range(13):
        # Zig-zag north so that there are curves to find.
        coords.append((lat + i * 0.0003, lon + (0.0002 if i % 2 else 0)))
    refs = list(range(1, 14))
    coords[6] = coords[6] + (7,)
    winding = {'join_type': 'ref', 'join_data': 'VT 1', 'ways': [
        {'id': 1, 'tags': {'highway': 'primary', 'ref': 'VT 1', 'name': 'Main St', 'surface': 'asphalt'},
         'refs': refs[0:5], 'coords': coords[0:5], 'nodes': {}},
        {'id': 2, 'tags': {'highway': 'primary', 'ref': 'VT 1', 'bridge': 'yes', 'oneway': 'no'},
         'refs': refs[4:9], 'coords': coords[4:9], 'nodes': {7: {'tags': {'highway': 'stop'}}}},
        {'id': 3, 'tags': {'highway': 'primary', 'ref': 'VT 1', 'junction': 'roundabout', 'parking:lane:both': 'parallel'},
         'refs': refs[8:13], 'coords': coords[8:13], 'nodes': {}},
    ]}
    straight = {'join_type': 'none', 'ways': [
        {'id': 4, 'tags': {'highway': 'service', 'access': 'private'},
         'refs': [20, 21], 'coords': [(45.0, -72.0), (45.01, -72.0)], 'nodes': {}},
    ]}
    return [winding, straight]

def prepared_collections():
    """The collections after the processing that the chains always do first."""
    collections = raw_collections()
    for processor in (AddSegments(), AddSegmentLengthAndRadius(), AddSegmentCurvature(), RollUpLength(), RollUpCurvature()):
        collections = list(processor.process(collections))
    return collections

def test_every_post_processor_has_arguments():
    assert set(MODULES) == set(ARGUMENTS)

@pytest.mark.parametrize('module_name, argv', [
    (module_name, argv) for module_name in MODULES for argv in ARGUMENTS.get(module_name, [])
])
def test_post_processor_parses_arguments_and_processes(module_name, argv):
    processor = processor_class(module_name).parse(list(argv))
    if module_name == 'add_segments':
        collections = raw_collections()
    else:
        collections = prepared_collections()
    result = list(processor.process(iter(copy.deepcopy(collections))))
    for collection in result:
        assert isinstance(collection['ways'], list)

@pytest.mark.parametrize('module_name', [m for m in MODULES if ARGUMENTS.get(m) and any(ARGUMENTS[m])])
def test_post_processor_rejects_unknown_arguments(module_name):
    with pytest.raises(SystemExit):
        processor_class(module_name).parse(['--no-such-argument'])
