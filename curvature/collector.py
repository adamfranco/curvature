import sys
import math
import resource
from copy import copy
import time
import osmium
from osmium import InvalidLocationError

def has_locations_on_ways(filename):
    """Answer whether the file's ways carry their node locations.

    PBF files written by `osmium add-locations-to-ways` say so in their header.
    Such files usually keep only tagged nodes, so a node location index built
    while reading them would be nearly empty and would replace the locations on
    the ways with invalid ones.
    """
    reader = osmium.io.Reader(filename, osmium.osm.osm_entity_bits.NOTHING)
    try:
        header = reader.header()
        features = []
        while True:
            feature = header.get('pbf_optional_feature_{}'.format(len(features)), '')
            if not feature:
                break
            features.append(feature)
    finally:
        reader.close()
    return 'LocationsOnWays' in features

# simple class that handles the parsed OSM data.
class WayCollector(osmium.SimpleHandler):
    collections = []
    routes = {}
    ways = []
    way_relations = {}
    coords = {}
    tagged_nodes = {}
    num_coords = 0
    num_ways = 0
    num_nodes = 0
    verbose = False
    roads = []

    def __init__(self):
        osmium.SimpleHandler.__init__(self)
        # Route-relation networks to join as part of another network, as a
        # dictionary of {network: network it is merged into}. For example,
        # {'US:VT:Town': 'US:VT'} joins the town-maintained sections of Vermont
        # state routes with the state-maintained sections of the same route.
        self.merge_networks = {}

    def log(self, msg):
        if self.verbose:
            sys.stderr.write("{}\t{mem:.1f}MB\n".format(msg, mem=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1048576))
            sys.stderr.flush()

    def parse(self, filename, callback):
        # Reinitialize if we have a new file
        self.collections = []
        self.coords = {}
        self.routes = {}
        self.ways = []
        self.way_relations = {}
        self.tagged_nodes = {}
        num_coords = 0
        num_ways = 0
        num_nodes = 0
        start_time = time.time()
        self.log("Loading {}".format(filename))
        self.log("Loading ways and nodes, each '-' is 100 ways, each '.' is 100 nodes, each row is 10,000 ways or nodes")

        if has_locations_on_ways(filename):
            self.log("{} has node locations on its ways, so no node index is needed".format(filename))
            self.apply_file(filename)
        else:
            self.apply_file(filename, locations=True, idx='sparse_mem_array')

        self.log("\nWays and nodes loaded matched in {}".format(filename))

        self.assign_ways_to_routes()
        self.join_ways()
        self.attach_tagged_nodes_to_ways()

        # Send our collected data to our callback function.
        self.log("Streaming collections, each '.' is 1% complete")
        if self.verbose:
            total = len(self.collections)
            if total < 100:
                collections_marker = 1
            else:
                collections_marker = round(total/100)
            i = 0
        for collection in self.collections:
            # status output
            if self.verbose:
                i += 1
                if not (i % collections_marker):
                    sys.stderr.write('.')
                    sys.stderr.flush()
            callback(collection)
        self.log('\nStreaming completed in {time:.1f}'.format(time=(time.time() - start_time)))

    # Save tagged nodes save the full details for later adding to ways.
    def node(self, node):
        if node.tags:
            new_node = {
                'tags': {},
                'lat': node.location.lat,
                'lon': node.location.lon,
            }
            for tag in node.tags:
                new_node['tags'][tag.k] = tag.v
            self.tagged_nodes[node.id] = new_node

            # status output
            if self.verbose:
                self.num_nodes = self.num_nodes + 1
                if not (self.num_nodes % 100):
                    sys.stderr.write('.')
                    if not (self.num_nodes % 10000):
                        sys.stderr.write('\n')
                    sys.stderr.flush()

    # Build our record of a highway way, or return None for a way to skip.
    def make_way(self, way):
        if 'highway' not in way.tags or (self.roads and way.tags['highway'] not in self.roads):
            return None
        # ignore single-point ways
        if len(way.nodes) < 2:
            self.log('\nSkipping single-point way: id: {}, tags: {}, nodes: {}\n'.format(way.id, way.tags, way.nodes))
            return None

        new_way = {'id': way.id, 'tags': {}, 'refs': [], 'coords': [], 'nodes': {}}
        for tag in way.tags:
            new_way['tags'][tag.k] = tag.v
        for node in way.nodes:
            try:
                # Read the location before recording anything, so that a
                # node without one leaves refs and coords in step.
                coords = (node.lat, node.lon)
                new_way['refs'].append(node.ref)
                new_way['coords'].append(coords)
            except InvalidLocationError as e:
                self.log('\nSkipping node: {} (x={}, y={}) because of error: {}\n'.format(node.ref, node.x, node.y, e))
        # ignore ways left with fewer than two located nodes
        if len(new_way['coords']) < 2:
            self.log('\nSkipping way with fewer than two located nodes: id: {}\n'.format(way.id))
            return None
        return new_way

    def log_way_progress(self):
        if self.verbose:
            if not self.num_ways:
                sys.stderr.write('\n')
            self.num_ways = self.num_ways + 1
            if not (self.num_ways % 100):
                sys.stderr.write('-')
                if not (self.num_ways % 10000):
                    sys.stderr.write('\n')
                sys.stderr.flush()

    def way(self, way):
        # callback method for ways
        new_way = self.make_way(way)
        if new_way is None:
            return

        # Hold the way until the whole file has been read: relations come
        # after ways, and membership in a route relation decides how the
        # way is joined.
        self.ways.append(new_way)
        self.log_way_progress()

    def relation(self, relation):
        # Remember which road-route relations each way belongs to. Relations are
        # joined on their network and ref so that a route split into several
        # relations (one per state, or one per direction) is joined as one, while
        # routes that share a number in different networks (US:US 2 and US:VT 2)
        # are kept apart, unless the networks are configured in merge_networks to
        # be joined as one. Relations without a ref, such as scenic byways, are
        # ignored: their ways overlap numbered routes and are joined on their
        # own tags instead.
        tags = relation.tags
        if tags.get('type') == 'route' and tags.get('route') == 'road' and tags.get('ref'):
            network = tags.get('network', '')
            network = self.merge_networks.get(network, network)
            ref = tags.get('ref')
            route = (('relation', network, ref), ' '.join(t for t in (network, ref) if t))
            for member in relation.members:
                if member.type == 'w':
                    routes = self.way_relations.setdefault(member.ref, [])
                    if route not in routes:
                        routes.append(route)

    # Tags that hold a route number, in the order they are tried.
    ref_tags = ['ref', 'official_ref', 'admin_ref', 'highway_ref', 'highway_authority_ref']

    def add_way_to_route(self, key, join_type, join_data, way):
        if key not in self.routes:
            self.routes[key] = {'join_type': join_type,
                                'join_data': join_data,
                                'ways': []}
        self.routes[key]['ways'].append(way)

    # Add our ways to route collections, matching them first by membership in
    # road-route relations, then by route-number, and lastly by name. These
    # route-collections will later be joined into longer segments so that
    # curvature calculations can extend over multiple way-segments that might be
    # split due to bridges, local names, speed limits, or other metadata changes.
    def assign_ways_to_routes(self):
        for way in self.ways:
            keys = self.route_keys(way)
            for key, join_type, join_data in keys:
                self.add_way_to_route(key, join_type, join_data, way)
            if not keys:
                self.collections.append({'join_type': 'none', 'ways': [way]})
        self.ways = []
        self.way_relations = {}

    # The routes a way is joined on, as a list of (key, join_type, join_data),
    # or an empty list for a way that is not joined to any other.
    def route_keys(self, way):
        tags = way['tags']
        if way['id'] in self.way_relations:
            return [(key, 'relation', join_data) for key, join_data in self.way_relations[way['id']]]
        ref_tag = next((t for t in self.ref_tags if t in tags), None)
        if ref_tag:
            return [(route, 'ref', route) for route in tags[ref_tag].split(';')]
        if tags.get('name', '') != '':
            return [(tags['name'], 'name', tags['name'])]
        return []

    def way_sort_key(self, way):
        # To encourage joining that continues along the length of route rather
        # than doubling back on roundabouts, ramps, islands, and other split-route
        # situations, sort the two-direction ways first, followed by one-way ways,
        # followed by roundabout ways.

        # We'll also sort the ways in descending order in the road hierarchy
        # in order to stay on higher-class roads when at similarly-named junctions.
        groupKey = 'a'
        if 'motorway' in way['tags']['highway']:
            highwayKey = 'a'
        elif 'trunk' in way['tags']['highway']:
            highwayKey = 'b'
        elif 'primary' in way['tags']['highway']:
            highwayKey = 'c'
        elif 'secondary' in way['tags']['highway']:
            highwayKey = 'd'
        elif 'tertiary' in way['tags']['highway']:
            highwayKey = 'e'
        elif 'unclassified' in way['tags']['highway']:
            highwayKey = 'f'
        elif 'residential' in way['tags']['highway']:
            highwayKey = 'g'
        else:
            highwayKey = 'h'

        # put one-way after 2-way ways
        if 'oneway' in way['tags']:
            if way['tags']['oneway'] == 'yes':
                groupKey = 'b'

        # Put link-roads in a group after non-link roads
        if '_link' in way['tags']['highway']:
            groupKey = 'c'
            if 'oneway' in way['tags']:
                if way['tags']['oneway'] == 'yes':
                    groupKey = 'd'

        # Put roundabouts, one-way junctions, and two-way junctions after non-junctions.
        # We want to stay on or get back on main roads if possible and not stay
        # looping around junctions.
        if 'junction' in way['tags']:
            # Put roundabouts last so that we try to exit them asap.
            if way['tags']['junction'] == 'roundabout' or way['tags']['junction'] == 'circular':
                groupKey = 'z'
            # Put other oneway ways next to last so we try to exit them if possible.
            elif 'oneway' in way['tags']:
                if way['tags']['oneway'] == 'yes':
                    groupKey = 'y'
                else:
                    # two-way junctions.
                    groupKey = 'x'
            else:
                # two-way junctions.
                groupKey = 'x'

        key = '{}{}-{}'.format(groupKey, highwayKey, str(way['id']).zfill(20))
        return key

    # Group ways into components that are connected through shared first or
    # last nodes, using union-find (disjoint-set union) on the endpoint node ids.
    # Branches, loops, and divided sections that split and rejoin all fall into
    # one component; the joining in join_ways() decides the chains within it.
    # The components are returned in the order their first way appears.
    @staticmethod
    def endpoint_components(ways):
        parent = {}

        def find(node):
            root = parent.setdefault(node, node)
            while root != parent[root]:
                root = parent[root]
            # Point every node on the path straight at the root.
            while node != root:
                parent[node], node = root, parent[node]
            return root

        for way in ways:
            first = find(way['refs'][0])
            last = find(way['refs'][-1])
            if first != last:
                parent[last] = first

        components = {}
        for way in ways:
            components.setdefault(find(way['refs'][0]), []).append(way)
        return list(components.values())

    # Join numbered/named routes end-to-end and add them to the way list.
    def join_ways(self):
        # status output
        start_time = time.time()
        i = 0
        total = len(self.routes)
        if total < 100:
            marker = 1
        else:
            marker = round(total/100)
        self.log("{} routes will be joined, each '.' is 1% complete".format(total))

        for route, route_data in self.routes.items():
            # status output
            if self.verbose:
                i = i + 1
                if not (i % marker):
                    sys.stderr.write('.')
                    sys.stderr.flush()

            # Ways are only joined at their first and last nodes, so ways in
            # different endpoint components can never end up in the same
            # collection. Joining each component on its own gives the same
            # collections while keeping the joining loop below, which grows
            # with the square of the number of ways, short for common names.
            for component in self.endpoint_components(route_data['ways']):
                # Sort ways so that joining always happens in the same order
                # even if the parser returns them in a different order.
                ways = sorted(component, key=lambda way: self.way_sort_key(way))

                while len(ways) > 0:
                    collection = {  'join_type': route_data['join_type'],
                                    'join_data': route_data['join_data'],
                                    'ways': [ways.pop(0)] }
                    # A list of all refs added to a collection. Checking this list will
                    # prevent creating non-linar forking structures.
                    collection_refs = [collection['ways'][0]['refs']]
                    # Loop through all our ways at least as many times as we have ways
                    # to be able to catch any that join onto the end after others have
                    # been joined on.
                    j = 0
                    max_loop = len(ways)
                    # Start our first iteration with the "collection_modified" flag set to True.
                    # After this first loop, if no ways get added to the base_way,
                    # there is no reason to keep looping until max_loop
                    collection_modified = True
                    while collection_modified and j < max_loop:
                        j = j + 1
                        # Set our modification flag to False so we can detect changes
                        # to the base_way.
                        collection_modified = False
                        unused_ways = []
                        # try to join to the begining or end
                        while len(ways) > 0:
                            way = ways.pop(0)
                            modified_this_pass = False
                            # join to the end of the base in order
                            if collection['ways'][-1]['refs'][-1] == way['refs'][0] and way['refs'][-1] not in collection_refs:
                                collection_modified = True
                                modified_this_pass = True
                                collection['ways'].append(way)
                                collection_refs = collection_refs + way['refs']
                            # join to the end of the base in reverse order
                            elif collection['ways'][-1]['refs'][-1] == way['refs'][-1] and way['refs'][0] not in collection_refs:
                                # Make a copy of the way before modifying it as it may be
                                # a member of other routes that will be joined in a different sequence.
                                way_copy = copy(way)
                                way_copy['refs'] = list(reversed(way_copy['refs']))
                                way_copy['coords'] = list(reversed(way_copy['coords']))
                                collection_modified = True
                                modified_this_pass = True
                                collection['ways'].append(way_copy)
                                collection_refs = collection_refs + way_copy['refs']

                            # join to the beginning of the base in order
                            elif collection['ways'][0]['refs'][0] == way['refs'][-1] and way['refs'][0] not in collection_refs:
                                collection_modified = True
                                modified_this_pass = True
                                collection['ways'].insert(0, way)
                                collection_refs =  way['refs'] + collection_refs

                            # join to the beginning of the base in reverse order
                            elif collection['ways'][0]['refs'][0] == way['refs'][0] and way['refs'][-1] not in collection_refs:
                                # Make a copy of the way before modifying it as it may be
                                # a member of other routes that will be joined in a different sequence.
                                way_copy = copy(way)
                                collection_modified = True
                                modified_this_pass = True
                                way_copy['refs'] = list(reversed(way_copy['refs']))
                                way_copy['coords'] = list(reversed(way_copy['coords']))
                                collection['ways'].insert(0, way_copy)
                                collection_refs = way_copy['refs'] + collection_refs
                            else:
                                unused_ways.append(way)
                            # If we've modified our collection with a new end-way, start looping
                            # again from our sorted list so that we join in the correct order.
                            if modified_this_pass:
                                ways = unused_ways + ways
                                unused_ways = []

                        # Continue on joining the rest of the ways in this route.
                        ways = unused_ways
                    # After we've either added all of the ways or looped the max_loop times,
                    # add this collection to our collections list and return to the start
                    # of our `while len(ways) > 0:` loop. The next remaining way in the
                    # ways list will become the basis for a new collection that may get
                    # some more of the remaining ways joined to it.
                    self.collections.append(collection)
        self.log('\nJoining completed in {time:.1f} seconds'.format(time=(time.time() - start_time)))

    # Add the tagged nodes a way references to the way.
    def attach_tagged_nodes(self, way):
        for j, ref in enumerate(way['refs']):
            if ref in self.tagged_nodes:
                # Add the node to the way.
                way['nodes'][ref] = self.tagged_nodes[ref]
                # Add the ref to the coords tuple to associate it.
                way['coords'][j] = (way['coords'][j][0], way['coords'][j][1], ref)

    # Attach tagged nodes to ways that reference them.
    def attach_tagged_nodes_to_ways(self):
        # status output
        start_time = time.time()
        i = 0
        total = len(self.collections)
        if total < 100:
            marker = 1
        else:
            marker = round(total/100)
        self.log("{} collections will have tagged nodes added '.' is 1% complete".format(total))

        for collection in self.collections:
            for way in collection['ways']:
                self.attach_tagged_nodes(way)

            # status output
            if self.verbose:
                i = i + 1
                if not (i % marker):
                    sys.stderr.write('.')
                    sys.stderr.flush()

        # Remove remaining tagged nodes as they are no longer needed.
        del self.tagged_nodes

        # status output
        if self.verbose:
            self.log('\nAdding tagged nodes completed in {time:.1f} seconds'.format(time=(time.time() - start_time)))
