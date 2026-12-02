# -*- coding: UTF-8 -*-
"""Helpers for curvature-output-postgis that don't need a database."""
from hashlib import sha1

# The tags that segment_ways refers to, and their defaults when a way doesn't
# have them.
TAG_DEFAULTS = (
    ('highway', ''),
    ('surface', 'unknown'),
    ('smoothness', 'unknown'),
    ('maxspeed', 'unknown'),
)

def way_tags(way):
    """Answer a way's name and the values of the tags in TAG_DEFAULTS."""
    tags = way['tags']
    return tags.get('name', ''), [tags.get(tag, default) for tag, default in TAG_DEFAULTS]

def build_segment(collection, tools):
    """Answer the curvature_segments row for a collection as a dict, or None
    if the collection is unpaved and so shouldn't be stored.

    id is a hash of the ways' ids and starting refs, so it stays the same
    from one load to the next while the collection does. hash is a hash of
    the content that is stored, so it changes when the row needs rewriting."""
    content_hash = sha1()
    coords = []
    way_ids = []
    for way in collection['ways']:
        segments = way['segments']
        coord = '{:0.6f} {:0.6f}'.format(segments[0]['start'][1], segments[0]['start'][0])
        coords.append(coord)
        content_hash.update(coord.encode('ascii'))
        for segment in segments:
            coord = '{:0.6f} {:0.6f}'.format(segment['end'][1], segment['end'][0])
            coords.append(coord)
            content_hash.update(coord.encode('ascii'))

        # The id will include by the way id and the starting ref as a single OSM
        # way might be split into multiple collections.
        way_id = "{}-{}".format(way['id'], way['refs'][0])
        way_ids.append(way_id)
        content_hash.update(way_id.encode('ascii'))

        name, (highway, surface, smoothness, maxspeed) = way_tags(way)
        # Only the name, highway and surface are hashed. Hashing the others
        # too would change every segment's hash, so all of them would be
        # rewritten on the next load.
        content_hash.update('{}-{}-{}'.format(name, highway, surface).encode('utf-8'))

    id_bytestring = ':'.join(way_ids).encode('ascii')
    id = sha1(id_bytestring).hexdigest()
    name = tools.get_collection_name(collection)
    curvature = int(tools.get_collection_curvature(collection))
    length = int(tools.get_collection_length(collection))
    surface = tools.get_collection_paved_style(collection)
    if surface == 'unpaved':
        return None

    content_hash.update(id_bytestring)
    content_hash.update(name.encode('utf-8'))
    content_hash.update('{}'.format(curvature).encode('ascii'))
    content_hash.update('{}'.format(length).encode('ascii'))

    return {
        'id': id,
        'name': name,
        'curvature': curvature,
        'paved': surface == 'paved',
        'length': length,
        'geom': 'LINESTRING({})'.format(','.join(coords)),
        'hash': content_hash.hexdigest(),
    }

def should_delete_missing(total):
    """Answer whether segments missing from the input should be deleted.

    No input at all most likely means that something upstream failed, so
    nothing is deleted then. Any input at all is taken to be complete."""
    return total > 0
