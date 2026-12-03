# -*- coding: UTF-8 -*-
import argparse
from curvature.collection_tools import InflateCurvatureNearbyProcessorAbstract
import sys

class InflateCurvatureNearTaggedNodes(InflateCurvatureNearbyProcessorAbstract):
    def __init__(self, curvature=1, tag=None, values=None, distance=0):
        self.tag = tag
        self.values = values
        super().__init__(curvature, distance)

    @classmethod
    def parse(cls, argv):
        parser = argparse.ArgumentParser(prog='inflate_curvature_near_tagged_nodes', description='Inflate the curvature on segments close to tagged nodes.')
        parser.add_argument('--curvature', type=int, default=1, help='The ammount of curvature to inflate')
        parser.add_argument('--tag', type=str, required=True, help='The tag to match on. Example: highway')
        parser.add_argument('--values', type=str, help='The tag values which will trigger inflating when found. Example: stop,give_way,traffic_signals,crossing,traffic_calming,mini_roundabout. If not specified, any value will match.')
        parser.add_argument('--distance', type=int, required=True, help='The number of meters forward and backward at which to inflate curvature. Example: 30')
        args = parser.parse_args(argv)
        if args.values:
            values = args.values.split(',')
        else:
            values = None
        return cls(args.curvature, args.tag, values, args.distance)

    def process_collection(self, collection):
        # A node in the middle of a road is both the end of one segment and
        # the start of the next, and where two ways meet it is in both ways.
        # Gather the segments near each place a matching node appears from
        # every segment that touches it, so that each is inflated once for
        # that node rather than once for each segment touching it.
        # Places are numbered along the collection: place k is the start of
        # its kth segment and the end of the one before.
        nearby_by_place = {}
        k = 0
        for i, way in enumerate(collection['ways']):
            for j, segment in enumerate(way['segments']):
                if len(segment['start']) == 3 and self.node_matches(way['nodes'][segment['start'][2]]):
                    nearby_by_place.setdefault(k, []).extend(self.segments_nearby(collection, i, j, 'start'))
                if len(segment['end']) == 3 and self.node_matches(way['nodes'][segment['end'][2]]):
                    nearby_by_place.setdefault(k + 1, []).extend(self.segments_nearby(collection, i, j, 'end'))
                k = k + 1
        for nearby in nearby_by_place.values():
            # Segments are dicts, so tell them apart by identity.
            for segment in {id(s): s for s in nearby}.values():
                self.inflate_segment_curvature(segment)
        return collection

    def node_matches(self, node):
        if self.tag in node['tags']:
            if self.values == None:
                return True
            elif node['tags'][self.tag] in self.values:
                return True
            else:
                return False
        else:
            return False
