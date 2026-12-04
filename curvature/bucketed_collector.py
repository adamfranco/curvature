# Collect and join ways in buckets so that memory is bounded by the largest bucket
# rather than by the whole input file.
#
# WayCollector holds every highway way of the input in memory until it is joined.
# Ways are only ever joined to ways that share their route key (a route relation's
# network and ref, a ref, or a name), so the joining can be split by key without
# changing the result. BucketedCollector reads the input in three passes:
#
#   A. Read the route relations only, and record which routes each way belongs to.
#   B. Read the nodes and ways, keep the tagged nodes, and write each way, with its
#      tagged nodes attached, to a bucket file chosen by a stable hash of each of
#      its route keys. Ways that are not joined are passed on straight away.
#      When the input carries node locations on its ways and jobs is more than one,
#      pass B is split across that many worker processes. Each repeats pass A,
#      which is quick, takes the ways whose id falls to it, and writes its own part
#      of every bucket and its own file of unjoined ways.
#   C. Join each bucket on its own, in parallel worker processes if asked, and pass
#      on its collections.
#
# The collections are the same as WayCollector's; only their order differs. With
# pass B split, that holds for input sorted by id, as OSM PBF files normally are.

import heapq
import multiprocessing
import os
import resource
import shutil
import sys
import tempfile
import time
import zlib

import msgpack
import osmium

from curvature.collector import WayCollector, has_locations_on_ways


def max_rss_mb():
    # ru_maxrss is in bytes on macOS and kilobytes on Linux.
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / 1048576 if sys.platform == 'darwin' else rss / 1024


def bucket_of(key, num_buckets):
    # Python's hash() of a string changes between runs, so use crc32 of the
    # packed key, which is the same in every process.
    return zlib.crc32(msgpack.packb(key, use_bin_type=True)) % num_buckets


def unpack_key(key):
    # Route-relation keys are tuples, which msgpack returns as lists.
    return tuple(key) if isinstance(key, list) else key


def join_bucket(bucket_paths, output_path):
    """Join the ways in the parts of one bucket and write the collections to output_path.

    Returns the number of collections and the worker's peak memory in MB.
    """
    collector = WayCollector()
    collector.collections = []
    collector.routes = {}
    # Ties in way_sort_key are broken by the order ways are added in, so add
    # them in the order of the input file. Each part is in file order, and a
    # sorted file has its ways in id order, so merge the parts by way id.
    files = [open(bucket_path, 'rb') for bucket_path in bucket_paths]
    try:
        parts = [msgpack.Unpacker(f, raw=False, strict_map_key=False) for f in files]
        records = parts[0] if len(parts) == 1 else heapq.merge(*parts, key=_record_way_id)
        for key, join_type, join_data, way in records:
            collector.add_way_to_route(unpack_key(key), join_type, join_data, way)
    finally:
        for f in files:
            f.close()
    collector.join_ways()
    with open(output_path, 'wb') as out:
        for collection in collector.collections:
            out.write(msgpack.packb(collection, use_bin_type=True))
    return len(collector.collections), max_rss_mb()


def _record_way_id(record):
    return record[3]['id']


def _join_bucket_args(args):
    return join_bucket(*args)


def write_bucket_part(filename, work_dir, num_buckets, part, num_parts, roads, merge_networks):
    """Pass B for the ways whose id falls to this part, in a worker process.

    Reads the route relations itself, then writes the part's ways to its own
    file of each bucket and its unjoined ways, as collections, to its own file.
    The input must carry node locations on its ways. Returns the number of
    tagged nodes, unjoined ways and way records, and the worker's peak memory in MB.
    """
    collector = WayCollector()
    collector.roads = roads
    collector.merge_networks = merge_networks
    collector.way_relations = {}
    collector.tagged_nodes = {}
    for relation in osmium.FileProcessor(filename, osmium.osm.RELATION):
        collector.relation(relation)
    bucket_files = [open(BucketedCollector.bucket_path(work_dir, i, part), 'wb', buffering=262144)
                    for i in range(num_buckets)]
    try:
        with open(BucketedCollector.unjoined_path(work_dir, part), 'wb', buffering=262144) as unjoined:
            def write_unjoined(collection):
                unjoined.write(msgpack.packb(collection, use_bin_type=True))
            writer = _BucketWriter(collector, bucket_files, write_unjoined, part, num_parts)
            writer.apply_file(filename)
    finally:
        for f in bucket_files:
            f.close()
    return len(collector.tagged_nodes), writer.num_unjoined, writer.num_records, max_rss_mb()


def _write_bucket_part_args(args):
    return write_bucket_part(*args)


class _BucketWriter(osmium.SimpleHandler):
    # Pass B: keep tagged nodes, then route each way to its buckets.

    def __init__(self, collector, bucket_files, callback, part=0, num_parts=1):
        osmium.SimpleHandler.__init__(self)
        self.collector = collector
        self.bucket_files = bucket_files
        self.callback = callback
        # Write only the ways whose id modulo num_parts is part.
        self.part = part
        self.num_parts = num_parts
        self.num_records = 0
        self.num_unjoined = 0

    def node(self, node):
        self.collector.node(node)

    def way(self, way):
        if way.id % self.num_parts != self.part:
            return
        collector = self.collector
        new_way = collector.make_way(way)
        if new_way is None:
            return
        # Nodes come before ways in a sorted file, so every tagged node is known.
        collector.attach_tagged_nodes(new_way)
        keys = collector.route_keys(new_way)
        if not keys:
            self.num_unjoined += 1
            self.callback({'join_type': 'none', 'ways': [new_way]})
        for key, join_type, join_data in keys:
            bucket = bucket_of(key, len(self.bucket_files))
            self.bucket_files[bucket].write(
                msgpack.packb([key, join_type, join_data, new_way], use_bin_type=True))
            self.num_records += 1
        collector.log_way_progress()


class BucketedCollector(WayCollector):

    def __init__(self, num_buckets=64, jobs=1, temp_dir=None, node_index='sparse_mem_array'):
        WayCollector.__init__(self)
        self.num_buckets = num_buckets
        self.jobs = jobs
        # Directory to make the bucket directory in. None uses the system default.
        self.temp_dir = temp_dir
        # A libosmium location index, such as 'sparse_file_array,/path/to/file',
        # or 'none' to use node locations stored on the ways. PBF input written by
        # osmium add-locations-to-ways is detected and never uses an index.
        self.node_index = node_index
        # If set, joined collections are copied to this binary stream as packed
        # msgpack without being unpacked, instead of being passed to the callback.
        self.output_stream = None

    def parse(self, filename, callback):
        self.collections = []
        self.routes = {}
        self.ways = []
        self.way_relations = {}
        self.tagged_nodes = {}
        start_time = time.time()
        work_dir = tempfile.mkdtemp(prefix='curvature-buckets-', dir=self.temp_dir)
        try:
            located = self.node_index == 'none' or has_locations_on_ways(filename)
            if self.jobs > 1 and located:
                self.num_parts = self.jobs
                self.write_buckets_in_parallel(filename, work_dir, callback)
            else:
                if self.jobs > 1:
                    self.log('Pass B: one process, as each would need its own node index. '
                             'Prepare the input with curvature-prepare to split pass B.')
                self.num_parts = 1
                self.read_route_relations(filename)
                self.write_buckets(filename, work_dir, callback)
            self.join_buckets(work_dir, callback)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        self.log('Collected {} in {:.1f} seconds'.format(filename, time.time() - start_time))

    # Pass A
    def read_route_relations(self, filename):
        start_time = time.time()
        self.log('Pass A: reading route relations from {}'.format(filename))
        for relation in osmium.FileProcessor(filename, osmium.osm.RELATION):
            self.relation(relation)
        self.log('Pass A: {} ways are members of road routes, {:.1f} seconds'.format(
            len(self.way_relations), time.time() - start_time))

    # Pass B
    def write_buckets(self, filename, work_dir, callback):
        start_time = time.time()
        self.log('Pass B: writing ways to {} buckets in {}'.format(self.num_buckets, work_dir))
        bucket_files = [open(self.bucket_path(work_dir, i, 0), 'wb', buffering=262144)
                        for i in range(self.num_buckets)]
        try:
            writer = _BucketWriter(self, bucket_files, callback)
            if self.node_index == 'none' or has_locations_on_ways(filename):
                self.log('Pass B: using the node locations on the ways, no node index')
                writer.apply_file(filename)
            else:
                writer.apply_file(filename, locations=True, idx=self.node_index)
        finally:
            for f in bucket_files:
                f.close()
        num_tagged_nodes = len(self.tagged_nodes)
        # Free what pass B needed before starting the joining workers.
        self.tagged_nodes = {}
        self.way_relations = {}
        self.log('\nPass B: {} tagged nodes, {} unjoined ways, {} way records, {}, {:.1f} seconds'.format(
            num_tagged_nodes, writer.num_unjoined, writer.num_records,
            self.bucket_sizes(work_dir), time.time() - start_time))

    # Pass B, split across worker processes
    def write_buckets_in_parallel(self, filename, work_dir, callback):
        start_time = time.time()
        self.log('Pass B: writing ways to {} buckets with {} jobs in {}, using the node '
                 'locations on the ways'.format(self.num_buckets, self.jobs, work_dir))
        tasks = [(filename, work_dir, self.num_buckets, part, self.num_parts,
                  list(self.roads), dict(self.merge_networks))
                 for part in range(self.num_parts)]
        num_unjoined = 0
        num_records = 0
        worker_rss = 0
        context = multiprocessing.get_context('spawn')
        with context.Pool(self.jobs) as pool:
            for tagged_nodes, unjoined, records, rss in pool.imap(_write_bucket_part_args, tasks):
                num_unjoined += unjoined
                num_records += records
                worker_rss = max(worker_rss, rss)
        self.log('Pass B: {} tagged nodes in each job, {} unjoined ways, {} way records, {}, '
                 'largest process {:.1f}MB, {:.1f} seconds'.format(
                     tagged_nodes, num_unjoined, num_records, self.bucket_sizes(work_dir),
                     worker_rss, time.time() - start_time))
        for part in range(self.num_parts):
            self.copy_output(self.unjoined_path(work_dir, part), callback)

    def bucket_sizes(self, work_dir):
        sizes = [sum(os.path.getsize(path) for path in self.bucket_paths(work_dir, i))
                 for i in range(self.num_buckets)]
        return 'buckets {:.1f}MB in all, largest {:.1f}MB'.format(
            sum(sizes) / 1048576, max(sizes) / 1048576)

    # Pass C
    def join_buckets(self, work_dir, callback):
        start_time = time.time()
        self.log('Pass C: joining {} buckets with {} jobs'.format(self.num_buckets, self.jobs))
        tasks = [(self.bucket_paths(work_dir, i), self.output_path(work_dir, i))
                 for i in range(self.num_buckets)]
        if self.jobs > 1:
            # spawn rather than fork: the parent may hold libosmium threads and
            # large structures the workers do not need.
            context = multiprocessing.get_context('spawn')
            with context.Pool(self.jobs) as pool:
                self.copy_outputs(tasks, pool.imap(_join_bucket_args, tasks), callback)
        else:
            self.copy_outputs(tasks, map(_join_bucket_args, tasks), callback)
        self.log('Pass C: {:.1f} seconds'.format(time.time() - start_time))

    def copy_outputs(self, tasks, results, callback):
        num_collections = 0
        worker_rss = 0
        for (bucket_paths, output_path), (count, rss) in zip(tasks, results):
            num_collections += count
            worker_rss = max(worker_rss, rss)
            self.copy_output(output_path, callback)
            for bucket_path in bucket_paths:
                os.remove(bucket_path)
        self.log('Pass C: {} joined collections, largest joining process {:.1f}MB'.format(
            num_collections, worker_rss))

    def copy_output(self, path, callback):
        # Pass on the packed collections in path, then remove it.
        with open(path, 'rb') as f:
            if self.output_stream is not None:
                shutil.copyfileobj(f, self.output_stream)
            else:
                for collection in msgpack.Unpacker(f, raw=False, strict_map_key=False):
                    callback(collection)
        os.remove(path)

    def bucket_paths(self, work_dir, i):
        return [self.bucket_path(work_dir, i, part) for part in range(self.num_parts)]

    @staticmethod
    def bucket_path(work_dir, i, part):
        return os.path.join(work_dir, 'bucket-{:05d}-{:03d}.msgpack'.format(i, part))

    @staticmethod
    def unjoined_path(work_dir, part):
        return os.path.join(work_dir, 'unjoined-{:03d}.msgpack'.format(part))

    @staticmethod
    def output_path(work_dir, i):
        return os.path.join(work_dir, 'joined-{:05d}.msgpack'.format(i))
