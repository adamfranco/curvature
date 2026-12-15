import sys
import mercantile
import geojson
from geojson import Feature, Polygon, MultiPolygon

# Class for building up an affected area from modified bounding-boxes.
class AffectedArea(object):

    def __init__(self):
        self.bbox = None

    # Record the bounding box of an affected area.
    #
    # bbox is decimal degrees with longitude -180 to +180 and Latitude -90 to +90.
    def record_affected(self, bbox):
        if self.bbox:
            self.bbox = self.bbox.union(bbox)
        else:
            self.bbox = bbox

    # Answer the affected bounding box
    def get_affected_bbox(self):
        return self.bbox

    # Answer the affected tiles at the zoom levels we're concerned with.
    #
    # Structure:
    #   [
    #     Tile(z=z0, x=x0, y=y0),
    #     Tile(z=z0, x=x1, y=y1),
    #     Tile(z=z0, x=x2, y=y2),
    #     Tile(z=z1, x=x3, y=y3),
    #     Tile(z=z1, x=x4, y=y4),
    #     ...
    #   ]
    def get_affected_tiles(self, max_zoom=20, min_zoom=None):
        # Add the tiles at the max zoom.
        affected_at_max = set(mercantile.tiles(
            self.bbox.west,
            self.bbox.south,
            self.bbox.east,
            self.bbox.north,
            [max_zoom],
            True))
        affected = affected_at_max

        # Recursively roll up affected tiles to lower zooms.
        if min_zoom is not None:
            z = max_zoom
            tiles = affected_at_max
            while z > min_zoom:
                tiles = self.roll_up_affected_tiles(tiles)
                z = z - 1
                affected = affected.union(tiles)

        return affected

    def roll_up_affected_tiles(self, tiles):
        affected = set()
        for tile in tiles:
            affected.add(mercantile.parent(tile))
        return affected

# BBox is decimal degrees with longitude -180 to +180 and Latitude -90 to +90.
class BBox(object):

    def __init__(self, west, south, east, north):
        # The minimum zoom-level to calculate affected tiles for.
        self.west = west
        self.south = south
        self.east = east
        self.north = north

    # Create a BBox from a list of coordinate tuples.
    #
    # coords are each (lat, lon)
    @classmethod
    def from_coords(cls, coords):
        bbox = None
        for coord in coords:
            coord_bbox = cls(coord[1], coord[0], coord[1], coord[0])
            if bbox is None:
                bbox = coord_bbox
            else:
                bbox = bbox.union(coord_bbox)
        return bbox

    # Return the union of two BBoxes.
    def union(self, bbox):
        unionNorth = max(self.north, bbox.north)
        unionSouth = min(self.south, bbox.south)
        unionWest = None
        unionEast = None

        # Case where bbox west intersects the range of current.
        myWidth = BBox.lon_distance_east(self.west, self.east)
        bboxWidth = BBox.lon_distance_east(bbox.west, bbox.east)
        if myWidth > BBox.lon_distance_east(self.west, bbox.west):
            # No need expand the bbox to the west
            unionWest = self.west
        # Case where curent west intersects the range of bbox.
        elif bboxWidth > BBox.lon_distance_east(bbox.west, self.west):
            # union west is that of the bbox.
            unionWest = bbox.west

        # Case where bbox east intersects the range of current.
        if myWidth > BBox.lon_distance_west(self.east, bbox.east):
            # No need expand the bbox to the west
            unionEast = self.east
        # Case where current east intersects the range of bbox.
        elif bboxWidth > BBox.lon_distance_west(bbox.east, self.east):
            # union east is that of the bbox.
            unionEast = bbox.east

        # If both east and west were overlapping the range of one of the boxes, we're done.
        if unionWest is not None and unionEast is not None:
            return BBox(unionWest, unionSouth, unionEast, unionNorth)

        # If the west side is overlapping, then we just need to pick our east.
        # This will be eastern edge furthest away from our western edge heading east.
        if unionWest is not None:
            if BBox.lon_distance_east(unionWest, bbox.east) > BBox.lon_distance_east(unionWest, self.east):
                return BBox(unionWest, unionSouth, bbox.east, unionNorth)
            else:
                return BBox(unionWest, unionSouth, self.east, unionNorth)

        # If the east side is overlapping, then we just need to pick our west.
        # This will be western edge furthest away from our east edge heading west.
        if unionEast is not None:
            if BBox.lon_distance_west(unionEast, bbox.west) > BBox.lon_distance_west(unionEast, self.west):
                return BBox(bbox.west, unionSouth, unionEast, unionNorth)
            else:
                return BBox(self.west, unionSouth, unionEast, unionNorth)

        # If we are still going here, our boxes don't overlap at all.
        # In this case we need to join them so that the distance between them is
        # minimized.
        # Measure the distance going west from each's west edge to the eastern
        # edge of the other.
        distanceA = BBox.lon_distance_west(self.west, bbox.east)
        distanceB = BBox.lon_distance_west(bbox.west, self.east)
        # if they are equally spaced, it doesn't matter, just pick one's west
        # and the other's east.
        if distanceA == distanceB:
            return BBox(self.west, unionSouth, bbox.east, unionNorth)
        # This means current sits closer to the east of bbox than vice versa.
        elif distanceA < distanceB:
            return BBox(bbox.west, unionSouth, self.east, unionNorth)
        # This means that current sits closer to the west of bbox.
        else:
            return BBox(self.west, unionSouth, bbox.east, unionNorth)

    def spans_antimeridian(self):
        return (self.west > self.east)

    # Calculate the longitudinal distance between two longitudes in degrees.
    @classmethod
    def min_lon_distance(cls, a, b):
        distance = (a - b) % 360
        if distance > 180:
            return 360 - distance
        else:
            return distance

    # Calculate the longitudinal distance going west.
    #
    # Python's % already answers 0 to 360 for a negative difference. Adding 360
    # first would round: for some longitudes (360 + a - a) is just under 360,
    # so a single point would measure as wrapping the whole world.
    @classmethod
    def lon_distance_west(cls, a, b):
        return (a - b) % 360

    # Calculate the longitudinal distance going east.
    @classmethod
    def lon_distance_east(cls, a, b):
        return (b - a) % 360


    # Create a BBox instance from a GeoJSON string.
    @classmethod
    def from_geojson_string(cls, geojson_string):
        return cls.from_geojson_obj(geojson.loads(geojson_string))

    # Create a BBox instance from a GeoJSON feature or feature collection.
    @classmethod
    def from_geojson_obj(cls, geojson_obj):
        # GeoJSON tuples are lon,lat and ours are lat,lon, so flip
        bbox = cls.from_coords(
            [(x, y) for y, x in geojson.utils.coords(geojson_obj)])
        # Add the BBox embedded in the GeoJSON if available.
        if 'bbox' in geojson_obj.keys():
            bbox = bbox.union(BBox(
                geojson_obj['bbox'][0],
                geojson_obj['bbox'][1],
                geojson_obj['bbox'][2],
                geojson_obj['bbox'][3]))
        return bbox

    # Export this BBox as a GeoJSON string.
    def as_geojson_string(self):
        return geojson.dumps(self.as_geojson_obj())

    # Export this BBox as a GeoJSON-formatted object.
    def as_geojson_obj(self):
        return Feature(
            bbox=[self.west, self.south, self.east, self.north],
            geometry=self.get_geojson_geometry())

    # Answer the GeoJSON geometry for the BBox, taking into account
    # the antimeridian.
    def get_geojson_geometry(self):
        # If the bbox crosses the antimeridian, export as a multipolygon.
        if self.west > self.east:
            return MultiPolygon([
                    # Western side.
                    ([
                        (self.west, self.south),
                        (180.0, self.south),
                        (180.0, self.north),
                        (self.west, self.north),
                        (self.west, self.south),
                    ]),
                    # Eastern side.
                    ([
                        (-180.0, self.south),
                        (self.east, self.south),
                        (self.east, self.north),
                        (-180.0, self.north),
                        (-180.0, self.south),
                    ])
                ])
        # Non-antimeridian-crossing areas.
        else:
            return Polygon([
                    [
                        (self.west, self.south),
                        (self.east, self.south),
                        (self.east, self.north),
                        (self.west, self.north),
                        (self.west, self.south),
                    ]
                ])
