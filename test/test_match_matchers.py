# Add our parent folder to our path
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import re
import pytest
from curvature.match import And, Or, Not, TagEmpty, TagEquals, TagContains, TagRegex, TagAndValueRegex, Id

def way(way_id, **tags):
    return {'id': way_id, 'tags': tags}

parking = way(1, highway='residential', **{'parking:lane:both': 'parallel'})
plain = way(2, highway='residential', surface='asphalt')
roundabout = way(3, highway='primary', junction='roundabout')
collection = {'ways': [plain, roundabout]}

def test_tag_contains():
    m = TagContains('highway', 'resid')
    assert m.match(parking)
    assert not m.match(roundabout)
    assert not TagContains('surface', 'asph').match(parking)
    assert m.match(collection)

def test_tag_regex_matches_tag_names():
    m = TagRegex('^parking:lane:')
    assert m.match(parking)
    assert not m.match(plain)
    assert not m.match(collection)
    assert TagRegex('^PARKING', re.IGNORECASE).match(parking)

def test_tag_and_value_regex():
    m = TagAndValueRegex('^parking:lane:(both|left|right)', 'parallel|diagonal')
    assert m.match(parking)
    assert not m.match(plain)
    assert not TagAndValueRegex('^parking:lane:', '^diagonal$').match(parking)
    assert TagAndValueRegex('^junction$', '^(roundabout|circular)$').match(collection)

def test_id():
    assert Id(1, 3).match(parking)
    assert not Id(1, 3).match(plain)
    assert Id(3).match(collection)
    assert not Id(99).match(collection)

def test_not_on_ways_and_collections():
    m = Not(TagEquals('junction', 'roundabout'))
    assert m.match_way(plain)
    assert not m.match_way(roundabout)
    # A collection matches a term if any of its ways do, so Not is true only
    # when none of them do.
    assert not m.match_collection(collection)
    assert m.match_collection({'ways': [plain, parking]})

def test_and_or_match_way():
    assert And(TagEquals('highway', 'residential'), TagEmpty('surface')).match_way(parking)
    assert not And(TagEquals('highway', 'residential'), TagEmpty('surface')).match_way(plain)
    assert Or(Id(99), TagEmpty('surface')).match_way(parking)
    assert not Or(Id(99), Id(98)).match_way(parking)

def test_and_or_match_collection():
    # Each term is checked against the whole collection, so the terms may be
    # met by different ways.
    assert And(TagEquals('surface', 'asphalt'), TagEquals('junction', 'roundabout')).match_collection(collection)
    assert Or(Id(99), Id(3)).match_collection(collection)
    assert not Or(Id(99), Id(98)).match_collection(collection)

@pytest.mark.parametrize('make', [
    lambda: TagEmpty(''),
    lambda: TagEquals('', 'x'),
    lambda: TagEquals('x', ''),
    lambda: TagContains('', 'x'),
    lambda: TagRegex(''),
    lambda: TagAndValueRegex('', 'x'),
    lambda: TagAndValueRegex('x', ''),
    lambda: Id(),
    lambda: And('not a matcher'),
    lambda: Or(Id(1), 'not a matcher'),
    lambda: Not('not a matcher'),
])
def test_matchers_reject_bad_arguments(make):
    with pytest.raises(ValueError):
        make()

def test_matchers_reject_malformed_input():
    with pytest.raises(ValueError):
        TagEquals('a', 'b').match_way({'id': 1})
    with pytest.raises(ValueError):
        TagEquals('a', 'b').match_collection({'id': 1})
