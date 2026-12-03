def segment(start, end, length=10, curvature=0, level=0):
    return {'start': start, 'end': end, 'length': length,
            'curvature': curvature, 'curvature_level': level}

def straight_collection(tags_per_way, segments_per_way=3, nodes=None):
    """A collection of ways joined end to end, each with segments_per_way
    10m segments with no curvature. Node refs are numbered from 1 along the
    whole collection. As from the collector, only the coords of tagged
    nodes carry their ref."""
    nodes = nodes or {}
    def coord(r):
        if r in nodes:
            return (0, r / 1000, r)
        return (0, r / 1000)
    ways = []
    ref = 1
    for i, tags in enumerate(tags_per_way):
        segments = []
        refs = [ref]
        for j in range(segments_per_way):
            segments.append(segment(coord(ref), coord(ref + 1)))
            ref += 1
            refs.append(ref)
        way_nodes = {}
        for r in refs:
            if r in nodes:
                way_nodes[r] = {'tags': nodes[r]}
        ways.append({'id': 100 + i, 'tags': tags, 'refs': refs,
                     'segments': segments, 'nodes': way_nodes})
    return {'join_type': 'ref', 'ways': ways}

def curvatures(collection):
    return [[s['curvature'] for s in way['segments']] for way in collection['ways']]

def levels(collection):
    return [[s['curvature_level'] for s in way['segments']] for way in collection['ways']]
