"""Plan and send Cloudflare cache purges for the tiles a database load changed.

curvature-output-postgis reports the bounding box of what it changed. The
tiles covering that box are stale in Cloudflare's cache, at every zoom.
Cloudflare can purge by URL prefix, and the tile server serves tiles at
quadkey URLs,

    https://<host>/v2/<tileset>/q/<quadkey>.<ext>

in which every tile's key starts with its parent's. So one prefix purge of a
tile at some "cut" zoom clears it and every tile under it, at all deeper
zooms. Tiles at zooms above the cut (lower numbers) are each much larger
than the changed area; purging everything under one of them would clear far
more than changed. Their prefixes are whole file names, <quadkey>.<ext>,
which match that one tile only.

Those tiles aren't purged by URL, because Cloudflare caches a separate copy
of a URL for each Origin header it is requested with, and a URL purge clears
only the copy for the Origin it names. Browsers send the map page's Origin.
A prefix purge clears every copy.

The cut zoom is chosen for each area: the deepest zoom at which the area
still needs no more than a set number of prefixes. A small area gets a deep
cut and so a precise purge; a country-sized one gets a shallower cut and a
handful of prefixes.

Tiles include features from half a tile beyond their edges, so a change near
an edge shows in the neighbouring tile too: each area is widened by half a
tile at the zoom being purged.
"""

import json
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

import mercantile

# The deepest latitude Web Mercator tiles reach.
MAX_LAT = 85.0511287798066
# The width of the Web Mercator world, in its meters.
WORLD_METERS = 2 * math.pi * 6378137.0


@dataclass(frozen=True)
class TileSet:
    """One tree of tile URLs: <path>/q/<quadkey>.<ext>, for zooms
    minzoom..maxzoom (tiles outside that range are never requested)."""
    path: str
    ext: str
    minzoom: int
    maxzoom: int


# What tile.roadcurvature.com serves at quadkey URLs.
DEFAULT_TILESETS = (
    TileSet('v2/vector/gte1000', 'mvt', 0, 19),
    TileSet('v2/vector/lt1000', 'mvt', 9, 19),
    TileSet('v2/raster/gte1000', 'png', 2, 9),
)


def select_tilesets(paths, tilesets=DEFAULT_TILESETS):
    """Answer the tile sets whose paths are given, in the order of tilesets.
    Raise ValueError naming any path that isn't one of them."""
    known = {ts.path for ts in tilesets}
    unknown = [path for path in paths if path not in known]
    if unknown:
        raise ValueError('unknown tile set {}; known: {}'.format(
            ', '.join(unknown), ', '.join(ts.path for ts in tilesets)))
    return tuple(ts for ts in tilesets if ts.path in paths)


@dataclass
class PurgePlan:
    """URL prefixes (host/path, no scheme) to purge."""
    prefixes: set = field(default_factory=set)
    # The cut zoom chosen for each area, in the order they were added.
    cut_zooms: list = field(default_factory=list)

    def update(self, other):
        self.prefixes |= other.prefixes
        self.cut_zooms += other.cut_zooms


def _wrap_lon(lon):
    """Bring a longitude into -180..180."""
    return ((lon + 180.0) % 360.0) - 180.0


def _shift_lat(lat, meters):
    """Move a latitude north (positive) or south by Web Mercator meters."""
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    x, y = mercantile.xy(0.0, lat)
    return max(-MAX_LAT, min(MAX_LAT, mercantile.lnglat(x, y + meters).lat))


def widen(bbox, zoom, buffer=0.5):
    """Answer (west, south, east, north) for a BBox widened on every side by
    `buffer` tiles at `zoom`. West may be greater than east, for an area
    that crosses the antimeridian."""
    tiles_across = 2 ** zoom
    dlon = 360.0 / tiles_across * buffer
    dmeters = WORLD_METERS / tiles_across * buffer

    width = (bbox.east - bbox.west) % 360.0
    if bbox.east - bbox.west == 360.0 or width + 2 * dlon >= 360.0:
        west, east = -180.0, 180.0
    else:
        west, east = _wrap_lon(bbox.west - dlon), _wrap_lon(bbox.east + dlon)
        # 180 and -180 are the same meridian; keep a box that ends there
        # from looking like it crosses it.
        if east == -180.0:
            east = 180.0
    south = _shift_lat(bbox.south, -dmeters)
    north = _shift_lat(bbox.north, dmeters)
    return west, south, east, north


def tiles_touching(bbox, zoom, buffer=0.5):
    """Answer the set of tiles at `zoom` whose content a change inside
    `bbox` could alter, allowing for the tiles' buffer."""
    west, south, east, north = widen(bbox, zoom, buffer)
    # mercantile.tiles() splits an area whose west is east of its east at
    # the antimeridian.
    return set(mercantile.tiles(west, south, east, north, [zoom]))


def choose_cut_zoom(bbox, min_cut=3, max_cut=12, max_prefix_tiles=32,
                    buffer=0.5):
    """Answer the deepest zoom in min_cut..max_cut at which the area touches
    no more than `max_prefix_tiles` tiles, or min_cut if none does."""
    for zoom in range(max_cut, min_cut - 1, -1):
        if len(tiles_touching(bbox, zoom, buffer)) <= max_prefix_tiles:
            return zoom
    return min_cut


def plan_purge(bbox, hosts, tilesets=DEFAULT_TILESETS, min_cut=3, max_cut=12,
               max_prefix_tiles=32, buffer=0.5):
    """Answer a PurgePlan for one changed area, on each of `hosts`."""
    if min_cut < 1:
        # A prefix purge at zoom 0 is everything under /q/.
        raise ValueError('min_cut must be 1 or more')
    cut = choose_cut_zoom(bbox, min_cut, max_cut, max_prefix_tiles, buffer)
    plan = PurgePlan(cut_zooms=[cut])

    cut_tiles = tiles_touching(bbox, cut, buffer)
    tiles_by_zoom = {z: tiles_touching(bbox, z, buffer) for z in range(cut)}
    for host in hosts:
        for ts in tilesets:
            # Everything at the cut zoom and deeper. A tile set that starts
            # deeper than the cut still lives under these.
            if cut <= ts.maxzoom:
                for tile in cut_tiles:
                    plan.prefixes.add('{}/{}/q/{}'.format(
                        host, ts.path, mercantile.quadkey(tile)))
            # Shallower zooms, one tile per prefix.
            for zoom in range(ts.minzoom, min(cut, ts.maxzoom + 1)):
                for tile in tiles_by_zoom[zoom]:
                    plan.prefixes.add('{}/{}/q/{}.{}'.format(
                        host, ts.path, mercantile.quadkey(tile), ts.ext))
    return plan


def plan_purges(bboxes, hosts, **kwargs):
    """Answer one PurgePlan covering several changed areas."""
    plan = PurgePlan()
    for bbox in bboxes:
        plan.update(plan_purge(bbox, hosts, **kwargs))
    return plan


class CloudflareError(Exception):
    pass


class CloudflarePurger:
    """Sends purge requests to Cloudflare's API, at most `batch_size`
    prefixes per request, waiting and retrying when rate-limited.

    On the Free plan prefix purges are limited to 5 requests a minute (with
    a burst of 25) and 100 prefixes a request. The token needs the Cache
    Purge permission for the zone.
    """

    API = 'https://api.cloudflare.com/client/v4/zones/{}/purge_cache'

    def __init__(self, zone_id, token, batch_size=100, max_retries=10,
                 sleep=time.sleep, urlopen=urllib.request.urlopen, log=None):
        self.url = self.API.format(zone_id)
        self.token = token
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.sleep = sleep
        self.urlopen = urlopen
        self.log = log or (lambda message: None)

    def purge(self, plan):
        """Purge everything in the plan; answer the number of requests."""
        requests = 0
        prefixes = sorted(plan.prefixes)
        for i in range(0, len(prefixes), self.batch_size):
            batch = prefixes[i:i + self.batch_size]
            self._send({'prefixes': batch})
            requests += 1
            self.log('Purged {} prefixes ({}-{} of {})'.format(
                len(batch), i + 1, i + len(batch), len(prefixes)))
        return requests

    def _send(self, body):
        data = json.dumps(body).encode('utf-8')
        for attempt in range(self.max_retries + 1):
            request = urllib.request.Request(self.url, data=data, method='POST', headers={
                'Authorization': 'Bearer ' + self.token,
                'Content-Type': 'application/json',
            })
            try:
                with self.urlopen(request, timeout=60) as response:
                    result = json.load(response)
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < self.max_retries:
                    wait = self._retry_after(e)
                    self.log('Rate-limited by Cloudflare; waiting {}s'.format(wait))
                    self.sleep(wait)
                    continue
                raise CloudflareError('Cloudflare purge failed: HTTP {}: {}'.format(
                    e.code, self._error_text(e))) from None
            if not result.get('success'):
                raise CloudflareError('Cloudflare purge failed: {}'.format(
                    result.get('errors')))
            return result
        raise CloudflareError('Cloudflare purge still rate-limited after retries')

    @staticmethod
    def _retry_after(error):
        try:
            return max(1, int(error.headers.get('Retry-After', '')))
        except (TypeError, ValueError):
            return 60

    @staticmethod
    def _error_text(error):
        try:
            return json.load(error).get('errors')
        except Exception:
            return error.reason
