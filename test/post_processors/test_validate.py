# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from curvature.post_processors.validate import Validate

def joined_collection(collection_id):
    return {'id': collection_id, 'ways': [
        {'id': 1, 'refs': [1, 2], 'coords': [(0, 0), (1, 1)],
         'segments': [{'start': (0, 0), 'end': (1, 1)}]},
        {'id': 2, 'refs': [2, 3], 'coords': [(1, 1), (2, 2)],
         'segments': [{'start': (1, 1), 'end': (2, 2)}]},
    ]}

def test_validate_passes_every_collection_through():
    collections = [joined_collection(i) for i in range(3)]
    result = list(Validate().process(iter(collections)))
    assert [c['id'] for c in result] == [0, 1, 2]

def test_validate_handles_empty_input():
    assert list(Validate().process(iter([]))) == []

def test_validate_is_silent_for_joined_ways(capsys):
    list(Validate().process(iter([joined_collection(0)])))
    assert capsys.readouterr().err == ''

def test_validate_reports_ways_that_dont_join(capsys):
    broken = joined_collection(0)
    broken['ways'][1]['refs'] = [9, 3]
    broken['ways'][1]['coords'] = [(5, 5), (2, 2)]
    broken['ways'][1]['segments'] = [{'start': (5, 5), 'end': (2, 2)}]
    good = joined_collection(1)
    result = list(Validate().process(iter([broken, good])))
    assert [c['id'] for c in result] == [0, 1]
    err = capsys.readouterr().err
    assert 'first refs 9 != previous way 1 last refs 2' in err
    assert 'first coord (5, 5) != previous way 1 last coord (1, 1)' in err
    assert 'first segment start (5, 5) != previous way 1 last segment end (1, 1)' in err

def test_validate_reports_malformed_collections_without_dropping_them(capsys):
    malformed = {'ways': [{'id': 1, 'refs': [1, 2], 'coords': []}, {'id': 2, 'refs': [2, 3], 'coords': []}]}
    result = list(Validate().process(iter([malformed, joined_collection(1)])))
    assert len(result) == 2
    assert 'Exception' in capsys.readouterr().err
