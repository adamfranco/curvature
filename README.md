![Vermont Route 17](http://www2.adamfranco.com/curvature/images/Page_Mill_Rd.jpg)

Curvature
============

Find roads that are the most curved or twisty based on [Open Street Map](http://www.openstreetmap.org/) (OSM) data.

The goal of this program is to help those who enjoy twisty roads (such as
motorcycle or driving enthusiasts) to find promising roads that are not well known.
It works by calculating a synthetic "curvature" parameter for each road segment
(known as a "way" in OSM parlance) that represents how twisty that segment is.
These twisty segments can then be output as KML files that can be viewed in Google Earth
or viewed in tabular form.

Project website and downloads: [roadcurvature.com](http://roadcurvature.com)

About the "curvature" parameter:
--------------------------------
The "curvature" of a way is determined by iterating over every set of three points
in the line. Each set of three points form a triangle and that triangle has a circumcircle
whose radius corresponds to the radius of the curve for that set. Since every line
segment (between two points) is part of two separate triangles, the radius of the curve
at that segment is considered to be the smaller, larger, or average of the radii for its member sets.
Now that we have a curve radius for each segment we can categorize each segment into
ranges of radii from very tight (short radius turn) to very broad or straight (long radius turn).
Once each segment is categorized its length can be multiplied by a weight to increase the
influence of the most curvy segments. By default a weight of 0 is given for straight segments,
1 for broad curves, and up to 2 for the tightest curves. The sum of all of the weighted
lengths gives us a number for the curvature of the whole line that corresponds proportionally
to the distance (in meters) that you will be in a turn.*

\* If all weights are 1 then the curvature parameter will be exactly the distance in turns.
The goal of this project however is to prefer tighter turns, so sharp corners are given an
increased weight.

About & License
---------------
Author: Adam Franco  
[https://github.com/adamfranco/curvature](https://github.com/adamfranco/curvature)  
[roadcurvature.com](http://roadcurvature.com)  
Copyright 2012 Adam Franco  
License: GNU General Public License Version 3 or later

Rendered Data
-------------
Rendered curvature files generated with this program can be dowloaded from [kml.roadcurvature.com](http://kml.roadcurvature.com/). Files are available for the entire world and are automatically updated approximately every two weeks.

Examples
--------
Below are links to some example KML files generated with Curvature. Additional files can
be found at [kml.roadcurvature.com/](http://kml.roadcurvature.com/).

* Pre-processing the [vermont-latest.osm.pbf](http://download.geofabrik.de/north-america/us/vermont-latest.osm.pbf) file.

        bin/curvature-collect -v --highway_types 'motorway,trunk,primary,secondary,tertiary,unclassified,residential,service,motorway_link,trunk_link,primary_link,secondary_link,service' vermont-latest.osm.pbf \
          | bin/curvature-collect  $verbose $input_file \
          | bin/curvature-pp filter_out_ways_with_tag --tag surface --values 'unpaved,dirt,gravel,fine_gravel,sand,grass,ground,pebblestone,mud,clay,dirt/sand,soil' \
          | bin/curvature-pp filter_out_ways_with_tag --tag service --values 'driveway,parking_aisle,drive-through,parking,bus,emergency_access' \
          | bin/curvature-pp add_segments \
          | bin/curvature-pp add_segment_length_and_radius \
          | bin/curvature-pp add_segment_curvature \
          | bin/curvature-pp filter_segment_deflections \
          | bin/curvature-pp split_collections_on_straight_segments --length 2414 \
          | bin/curvature-pp roll_up_length \
          | bin/curvature-pp roll_up_curvature \
          | bin/curvature-pp filter_collections_by_curvature --min 300 \
          | bin/curvature-pp sort_collections_by_sum --key curvature --direction DESC \
          > vermont.msgpack

* A basic KML file generated with a minimum curvature of 300 using the pre-processed
  [vermont-latest.osm.pbf](http://download.geofabrik.de/north-america/us/vermont-latest.osm.pbf)
  file (above).

  This file includes all ways in the input file that have a curvature value greater than 300
  and are not marked as unpaved. As mentioned above, a curvature of 300 this means that these
  ways have at least 150 meters of tight curves with a radius of less than 30 meters, 300 meters
  of gentle curves with a radius less than 175 meters, or a combination thereof.

  In practice, a curvature of 300 is useful for finding roads that might be a bit fun
  in a sea of otherwise bland options. While more curvy roads will also be included, roads
  in the 300-600 range tend to be pleasant rather than exciting.

        cat vermont.msgpack \
          | bin/curvature-pp filter_collections_by_curvature --min 300 \
          | bin/curvature-output-kml --min_curvature 300 --max_curvature 20000 \
          > vermont.c_300.kml

  [vermont.c_300.kml](http://kml.roadcurvature.com/north_america/us/vermont.c_300.kmz)

  An additional note: Vermont has approximately [8,000 miles of dirt roads and only 6,000 miles
of paved roads](http://www.nytimes.com/1996/06/24/us/in-slow-paced-vermont-the-dirt-road-reigns.html).
  At the time of this writing most of the dirt roads were not tagged as such in Open Street
  Map, leading to the inclusion of many dirt roads in the KML file above. I have tagged
  many of the roads in my region with appropriate 'surface' tags, but there is more to be done.
  Head to [openstreetmap.org](http://www.openstreetmap.org/) and help tag roads with appropriate
  surfaces so that we can better filter our results.

* A basic KML file generated with a minimum curvature of 1000 using the pre-processed
  [vermont-latest.osm.pbf](http://download.geofabrik.de/north-america/us/vermont-latest.osm.pbf)
  file (above).

  This file includes all ways in the input file that have a curvature value greater than 1000
  and are not marked as unpaved. As mentioned above, a curvature of 1000 this means that these
  ways have at least 500 meters of tight curves with a radius of less than 30 meters, 1000 meters
  of gentle curves with a radius less than 175 meters, or a combination thereof.

  In practice a minimum curvature of 1000 is useful for finding the best roads in a region.
  There will be many roads that are quite fun but don't quite make the cut, but all of the
  roads listed will be very curvy.

        cat vermont.msgpack \
          | bin/curvature-pp filter_collections_by_curvature --min 1000 \
          | bin/curvature-output-kml --min_curvature 1000 --max_curvature 20000 \
          > vermont.c_1000.kml

  [vermont.c_1000.kml](http://kml.roadcurvature.com/north_america/us/vermont.c_1000.kmz)

* Multi-colored KML files generated with a minimum curvature of 1000 using the pre-processed
  [vermont-latest.osm.pbf](http://download.geofabrik.de/north-america/us/vermont-latest.osm.pbf)
  file (above).

  This file colors the ways listed in the second example based on curve radius.
  Zoom on corners to see the shading. Green segments do not contribute to the 'curvature' value
  while yellow, orange, and red segments do.

        cat vermont.msgpack \
          | bin/curvature-pp filter_collections_by_curvature --min 1000 \
          | bin/curvature-output-kml-curve-radius \
          > vermont.c_1000.curves.kml

  [vermont.c_1000.curves.kml](http://kml.roadcurvature.com/north_america/us/vermont.c_1000.curves.kmz)  

* All of the commands above, combined into a single script `processing_chains/adams_defaults.sh`:

        mv vermont-latest.osm.pbf vermont.osm.pbf
        processing_chains/adams_defaults.sh -v vermont.osm.pbf

* More examples can be seen at [roadcurvature.com](http://roadcurvature.com/)

Installation
============

Curvature needs Python 3.10 or later and these Python packages:

* [osmium](https://pypi.org/project/osmium/) (pyosmium) to read OSM files
* [msgpack](https://pypi.org/project/msgpack/) 1.0 or later
* [mercantile](https://pypi.org/project/mercantile/) and
  [geojson](https://pypi.org/project/geojson/)
* [psycopg2](https://pypi.org/project/psycopg2/) (`psycopg2-binary` from pip), only for loading output into
  PostGIS with `curvature-output-postgis`

The processing chains also use `zip` and the standard Unix tools.

To collect large regions with less memory, `curvature-prepare` also needs
[osmium-tool](https://osmcode.org/osmium-tool/) (`sudo apt install osmium-tool`,
`brew install osmium-tool`, or `sudo port install osmium-tool`). See
[Collecting large regions](#collecting-large-regions).

On Debian or Ubuntu
-------------------
All of the dependencies are packaged:

    sudo apt install python3-pyosmium python3-msgpack python3-mercantile python3-geojson python3-psycopg2 zip

Then download Curvature and run one of the provided processing chains from the
checkout; nothing else needs installing:

    git clone https://github.com/adamfranco/curvature.git
    cd curvature
    ./processing_chains/adams_default.sh -h

With pip
--------
pip installs the dependencies (pyosmium includes prebuilt wheels for Linux,
macOS and Windows) and puts the `curvature-*` commands on your `PATH`. Use a
virtual environment:

    git clone https://github.com/adamfranco/curvature.git
    cd curvature
    python3 -m venv .venv
    . .venv/bin/activate
    pip install .            # or: pip install '.[postgis]'

On Linux, pyosmium's wheels need the expat library. Most systems have it, but
minimal ones such as the `python:*-slim` Docker images need
`apt install libexpat1` first.

The processing chains run the scripts from `bin/` in the checkout, so they work
either way.

With Docker
-----------
[CurvatureBuilder](https://github.com/adamfranco/CurvatureBuilder) builds a
Docker image with Curvature and its dependencies, and uses it to download
Geofabrik extracts and process them on a schedule.

Running tests
-------------
Install pytest (`pip install '.[test]'` or `sudo apt install python3-pytest`),
then run it from the project directory:

    python3 -m pytest

Usage
=====
Curvature works with Open Street Map (OSM) XML data files. While you can export these from a
small area directly from [openstreetmap.org](http://www.openstreetmap.org/) , you are limited to a
small area with a limited number of points so that you don't overwhelm the OSM system. A better
alternative is to download daily exports of OSM data for your region from
[Planet.osm](https://wiki.openstreetmap.org/wiki/Planet.osm).

This script was developed using downloads of the US state OSM data provided at:
[download.geofabrik.de/openstreetmap](http://download.geofabrik.de/openstreetmap/north-america/us/)

Once you have downloaded a .osm or .osm.pbf file that you wish to work with, you can run one of the the predefined processing changes with their default options:

    ./processing_chains/adams_defaults.sh -v vermont.osm.pbf

This will generate a set of compressed KMZ files that includes lines for all of the matched segments.

Use

    ./processing_chains/adams_defaults.sh -h

for more options.

Basic KML Output
----------
Open the KML files in Google Earth. GoogleEarth can become overloaded with giant KML files, so the
default mode is to generate a single placemark for each matching way that has a single-color
line-string. On a reasonably modern computer even large files such as roads with curvature greater
than 300 in California can be rendered when formatted in this way.

Colored-curves KML Output
--------------------
Additionally, this script allows rendering of ways as a sequence of segments color-coded based on
the curvature of each segment. These 'colorized' KML files provide a neat look at the radius of turns and are especially useful when tuning the radii and weights for each level to adjust which ways are matched. The color-coding is as follows: straight segments are green and the four levels of curves are color-coded from yellow to red with decreasing turn radii.

Unfortunately, these multi-colored ways are significantly more difficult for GoogleEarth to render
than the longer single-color segments, so try to avoid files larger than about 40MB. Google Earth
can easily handle smaller areas like Vermont with a curvature of 300, but larger regions (like
California) may need to be trimmed down with a bounding box if you wish to make usable multicolor
KML files.

Building your own processing scripts
====================================
The processing-chains in `curvature/processing_chains/` are just a few examples of ways to use this
program. You can easily pipe output from one filter to the next to modify the data stream to your liking.

The easiest way to create your own processing chain is to copy `adams_default.sh` and edit the
sequence of steps to filter more or fewer road segments.

Collecting
----------
Usually, any processing-chain will start with a call to the `bin/curvature-collect` script to take
the input `.osm.pbf` data and convert it to a stream of *collections*. Each *collection* is an
ordered sequence of one or more Open Street Map *ways*. Where possible, *ways* are joined end to end
into long sequences that belong to road route relations (`type=route` + `route=road`) with the
same `network` and `ref`, so a route split into several relations, such as one per state, is joined
as one, while routes with the same number in different networks (`US:US 2` and `US:VT 2`) are not.
Networks that are parts of one route system can be joined anyway with the `--merge_networks`
option, a comma-separated list of `network=merged-into-network` pairs. For example,
`--merge_networks 'US:VT:Town=US:VT'`, used by the included processing chains, joins the
town-maintained sections of Vermont state routes with their state-maintained sections, and their
`join_data` uses the merged-into network (`US:VT 140`).
Road route relations without a `ref`, such as scenic byways, are ignored. Ways that aren't members
of any of these relations are joined on a shared `ref` tag (used for routes, like `US 7`;
`official_ref`, `admin_ref`, `highway_ref`, and `highway_authority_ref` are also used) or, failing
that, a shared `name` tag. Each collection's `join_type` is `relation`, `ref`, `name`, or `none`,
and its `join_data` is what it was joined on: the relation's `network` and `ref` separated by a
space, or the way's ref or name.
This collecting process gives us the most complete linear "roads" it is possible to extract from the
data and allows us to look at a long shape of a road as a unit even if it is broken up into many
different ways to account for changing speed-limit tags, bridge tags, etc.

The input of the collecting process is an osm-xml file or an `.osm.pbf` file. The output is
a MessagePack stream written to STDOUT, which can then either be piped to another script or
written to a file.

Example, writing to a file:

    bin/curvature-collect -v ~/Downloads/vermont.osm.pbf > vermont.msgpack

Example, piping to other scripts:

    bin/curvature-collect -v ~/Downloads/vermont.osm.pbf | bin/msgpack-reader

Note the binary MessagePack format is very fast to read/write, but it is not particularly
space-efficient. When writing to disk (instead of piping between scripts) it may
be faster (and is definitely more space-efficient) to pipe the MessagePack data through
GZIP:

    bin/curvature-collect -v ~/Downloads/vermont.osm.pbf | gzip > vermont.msgpack.gz

    cat vermont.msgpack.gz | gunzip | bin/msgpack-reader | head -n 50

Collecting large regions
------------------------
By default `curvature-collect` holds every highway way of its input, and an index of
the location of every node, in memory until the ways are joined. The memory it
needs grows with the size of the input: about 1.2 GB for Vermont (a 46 MB
`.osm.pbf` file) and 8.3 GB for Mexico (650 MB). Two experimental options reduce
this, and can be used separately or together:

1. `curvature-prepare` shrinks the input to what `curvature-collect` reads and stores
   each node's location on the ways that use it, so that no node index is needed.
2. `curvature-collect --buckets` writes the ways to temporary files grouped by the
   route they are joined on, then joins one file at a time.

For example:

    bin/curvature-prepare -v -t /data/scratch mexico-latest.osm.pbf mexico-highways.osm.pbf
    bin/curvature-collect -v --buckets 64 --jobs 4 --temp_dir /data/scratch mexico-highways.osm.pbf \
      | bin/curvature-pp ...

Measured on Mexico, with the same collections as output each time:

| | Time | Peak memory | Temporary files |
|---|---|---|---|
| `curvature-collect` | 14.0 minutes | 8.3 GB | none |
| `curvature-collect --buckets 64 --jobs 4` | 4.3 minutes | 2.9 GB | 570 MB of buckets |
| `curvature-prepare` | 19 seconds | 2.4 GB | 370 MB filtered file |
| then `curvature-collect --buckets 64` on its output | 2.4 minutes | 0.4 GB | 570 MB of buckets |
| or `curvature-collect --buckets 64 --jobs 4` on its output | 48 seconds | 1.8 GB, in four processes of 0.45 GB | 570 MB of buckets, and the unjoined ways |

### Preparing the input

`curvature-prepare [-v] [-t temp/dir] [-i index-type] input.osm.pbf output.osm.pbf`
runs two [osmium-tool](https://osmcode.org/osmium-tool/) commands:

* `osmium tags-filter` keeps the highway ways, the nodes they use, and the road route
  relations (`route=road`) and writes them to a temporary file in the `-t`
  directory (default: `$TMPDIR` or `/tmp`). This file is about 40–60% of the
  size of the input, and is deleted when the script finishes.
* `osmium add-locations-to-ways` writes the output file with each way's node
  locations stored on the way, keeping only the nodes that have tags, such as
  traffic signals and crossings. The output is about the same size as the
  temporary file.

Both are fast, multi-threaded C++ programs. The second builds its own node location
index, in memory by default (`-i flex_mem`). For very large inputs, such as a
continent or the planet, give it a file-based index instead:
`-i sparse_file_array,/data/scratch/nodes.idx` uses about 16 bytes per node in the
filtered file, and `-i dense_file_array,/data/scratch/nodes.idx` about 8 bytes for
every node id up to the highest one, which is the better choice for the planet. Put
the index on an SSD: it is read in random order. See
`osmium add-locations-to-ways -I` for the index types, and delete the index file
afterwards.

`curvature-collect` recognizes a prepared file from its header and reads the node
locations from its ways, with or without `--buckets`. It gives the same collections
as it does from the original file.

### Joining in buckets

With `--buckets N`, `curvature-collect` reads its input in three passes:

1. It reads the road route relations and records which routes each way belongs to.
2. It reads the nodes and ways. It keeps the tagged nodes in memory and adds them to
   the ways that use them. Then it appends each way to one of `N` bucket files,
   picked by the route the way is joined on (relation, `ref`, or `name`), once for
   each route the way belongs to. Ways that aren't joined to any others are output
   straight away. On a prepared file, `--jobs` splits this pass across processes:
   see below.
3. It joins the ways in each bucket file on its own, `--jobs` buckets at a time in
   separate processes, and outputs the collections. It deletes each bucket file
   when it has been joined.

Ways are only ever joined to ways of the same route, and every way of a route goes
into the same bucket, so the collections are the same as without `--buckets`. Only
their order differs. That matters only where the order does, as with the `head`
post processor. Most of the included processing chains sort the collections with
`sort_collections_by_sum`.

The options:

* `--buckets N`: the number of bucket files. More buckets mean smaller ones, and
  less memory for each process that joins them. A joining process needs about ten
  times the size of the bucket file it is joining: on Mexico the largest of 64
  buckets was 14 MB and its process peaked at 140 MB. All `N` files are open while
  the second pass writes them, so `N` must stay below your limit of open files
  (`ulimit -n`, often 256 on macOS and 1024 on Linux), or the collection stops with
  `Too many open files`. Raise the limit with `ulimit -n 4096` first if you need
  more buckets. The default, 0, joins everything in memory without buckets.
* `--jobs J`: how many processes to use. The third pass joins `J` buckets at once,
  so it needs about `J` times the memory of one joining process. On a prepared file
  the second pass, which takes most of the time, is split as well: each of `J`
  processes reads the whole file, takes the ways whose id falls to it, and writes
  its own part of every bucket, and its unjoined ways to a file of their own. Each
  of these processes holds all the tagged nodes and the list of ways in route
  relations, so this pass needs about `J` times the memory of the single process it
  replaces. On a file that isn't prepared, the second pass stays in one process, as
  each would need its own node location index. On Mexico the second pass took 128
  seconds in one process and 41 with four. More than four didn't help on a laptop
  with six performance cores, as each process also spends time reading the parts of
  the file that aren't its own. With the second pass split, the collections are the
  same as without it for input sorted by id, as `.osm.pbf` files from Geofabrik and
  `curvature-prepare` are.
* `--temp_dir DIR`: where to write the bucket files. Default: the system temporary
  directory. On Linux, `/tmp` is often a `tmpfs` that is kept in memory, which
  defeats the purpose, so point this at a disk.
* `--node_index INDEX`: the node location index for input that isn't prepared, as
  a libosmium index type such as `sparse_file_array,/data/scratch/nodes.idx` (the
  same names as `osmium add-locations-to-ways -I` lists). Default:
  `sparse_mem_array`, in memory. A prepared file needs no index and ignores this
  option. `none` reads the node locations from the ways, for other files that
  store them there.

#### Temporary storage

The bucket files together are about the size of the input `.osm.pbf` file, as they
hold each highway way's tags, node ids and coordinates in uncompressed
MessagePack. A way on several routes is written once for each. While the buckets
are joined, the joined output of each bucket is also written to the same directory
until it is copied to the output, so allow up to about twice the size of the
buckets. With the second pass split, the ways that aren't joined are written to the
same directory as well, until that pass ends. Everything is deleted when `curvature-collect` finishes, also when it
fails.

The bucket files are written and read from start to end, never in random order, so
an ordinary disk is fine. Only a node location index, made by `curvature-prepare`
or given with `--node_index`, needs fast random reads.

What is left in memory during the second pass is the tagged nodes and the list of
ways in route relations. `curvature-prepare` keeps far fewer tagged nodes: Mexico's
full extract has 2.3 million, mostly points of interest that aren't on a road,
while its prepared file has the 360,000 that highways use.

Reading the MessagePack stream
------------------------------
When developing processing-chains, it is sometimes helpful to get a human-readable
view of the output at each stage. The `bin/msgpack-reader` program takes a MessagePack
stream on STDIN and writes a human-readable version of the data on STDOUT. Example:

    bin/curvature-collect -v ~/Downloads/vermont.osm.pbf | bin/msgpack-reader | head -n 50

    {   'join_type': 'none',
    'ways': [   {   'coords': [   [43.6371221, -72.33376860000001],
                                  [43.6372364, -72.33391470000001],
                                  [43.6375166, -72.33431750000001],
                                  [43.6376378, -72.33447530000001],
                                  [43.6378658, -72.3347415],
                                  [43.6379279, -72.33480050000001],
                                  [43.6380124, -72.33487350000001],
                                  [43.6381617, -72.33499220000002],
                                  [43.6382817, -72.33507130000001],
                                  [43.6384463, -72.33515430000001],
                                  [43.638724499999995, -72.33528830000002],
                                  [43.639139199999995, -72.33549630000002],
                                  [43.63962419999999, -72.33573870000002],
                                  [43.640433299999984, -72.33617290000034],
                                  [43.64048309999998, -72.33620290000033],
                                  [43.640566299999996, -72.33625740000002]],
                    'id': 4217987,
                    'refs': [   25060849,
                                25060861,
                                25060855,
                                25060841,
                                25060845,
                                25060835,
                                25062311,
                                25062317,
                                25062321,
                                25062326,
                                25062331,
                                25062337,
                                25062343,
                                652095695,
                                652095698,
                                25062350],
                    'tags': {   'destination:ref': 'I 91 North',
                                'highway': 'motorway_link',
                                'oneway': 'yes',
                                'surface': 'asphalt',
                                'tiger:cfcc': 'A63',
                                'tiger:county': 'Windsor, VT'}}]}

The `head` *post processor* is also helpful for viewing output as it will truncate
the output to just the first *n* collections (whereas the POSIX `head` command
works on number of lines).

Example:

    bin/curvature-collect -v ~/Downloads/vermont.osm.pbf | bin/curvature-pp head -n 2 | bin/msgpack-reader

Calculating
-----------
The filter, splitting, sorting, and modifying operations are handled by a set of *post processors*
found at `curvature/cuvature/post_processors/`. *Post processors* are called by piping the
MessagePack stream to the `bin/curvature-pp` program with the post-processor desired as
the first argument.

The `add_segments`, `add_segment_length_and_radius`, `add_segment_curvature`, and
`filter_segment_deflections` *post processors* are generally used together to
analyze the geometry of each *way*.

1. `add_segments` converts the sequence of coordinates that make up a *way* into
   pairs of coordinates that make up a line-segment. This new *segment* object in
   the data stream can then have additional calculations performed on it.

2. `add_segment_length_and_radius` calculates the length of the segment as well as the
   curve-radius for that segment.

3. `add_segment_curvature` multiplies a radius-classified weight by the segment-length
   to give us the *cuvature* value for the segment.

4. `filter_segment_deflections` looks for jiggles in otherwise straight ways and filters
   out the curvature value for these segments to prevent noisy data from being interpreted
   the same as hairpin curves.

Other calculating *post-processors* are `roll_up_length`, `roll_up_curvature`, and
`remove_way_properties`.

Filtering and splitting
-----------------------
The `filter_xxxx_ways_xxxx`, `filter_collections_by_xxxx` and `split_collections_on_xxxx`
*post processors* allow you to remove collections (or portions of collections) that
don't meet your criteria.

For example, you may only want to include roads that are paved, so you might use the
`filter_out_ways_with_tag` *post processor* to remove ways that have `surface` tags that
indicate an unpaved road-surface.

    cat vermont.msgpack | bin/curvature-pp filter_out_ways_with_tag --tag surface --values 'unpaved,dirt,gravel,fine_gravel,sand,grass,ground,pebblestone,mud,clay,dirt/sand,soil' | bin/msgpack-reader

You can also filter on complex boolean expressions using the `filter_out_ways` *post processor*, such
as all of the driveways in the US that were incorrectly imported as unnamed 'residential' ways:

    cat vermont.msgpack | bin/curvature-pp filter_out_ways --match 'And(TagEmpty("name"), TagEmpty("ref"), TagEquals("highway", "residential"), TagEquals("tiger:reviewed", "no"))' | bin/msgpack-reader

The `filter_xxxx_ways_xxxx` and `split_collections_on_xxxx` *post processors* will break
apart collections into multiple resulting collections, so if you ran the above example
on an input file that had a road that started paved, became gravel, then became paved again,
the output would have 2 *collections* (one for each paved portion) and the gravel portion would be dropped.

The `filter_collections_by_xxxx` *post processors* simply drop entire collections without
modifying them. For example, you could exclude road-sections shorter than 1 mile (1609 meters) with:

    cat vermont.msgpack | bin/curvature-pp filter_collections_by_length --min 1609 | bin/msgpack-reader

Output
------
After you have massaged the data to your liking, you can then pipe the MessagePack stream
to one of the output programs like `bin/curvature-output-kml` or `bin/curvature-output-tab`
to write a data-file. Example:

    cat vermont.msgpack | curvature-output-kml > doc.kml

GeoJSON Output
--------------
Use the `curvature-output-geojson` script to export results as a GeoJSON file that
can be used in many GIS programs.

    cat vermont.msgpack | curvature-output-geojson > veromnt.geojson

PostGIS Output
--------------
In addition to writing KML and text files, Curvature can also insert each segment
into a PostGIS database.

You will need a PostGIS database server and account credentials to access it.
The database schema expected can be found in [output-master/curvature.sql](output-master/curvature.sql).
Once your database is set up and the schema created you can insert batches of curvature
data using the `curvature-output-postgis` output. For example:

    cat vermont.msgpack | bin/curvature-output-postgis -v \
      --source north_america/us/vermont --clear \
      --database curvature --user curvatureuser --password curvaturepassword

The `--source` option provides a shared key for this working data set to allow you
to build up and refresh a world-wide database one region at a time. The `--clear`
option tells the output to clear existing values associated with the source before
inserting the new ones. `--host` and `--port` options are also available.

Nothing is committed until all of the input has been loaded. To follow a long
load, add `--progress-file /tmp/curvature-progress`: every few seconds the file
is replaced with the counts so far, and the summary is left in it at the end.

Segments are sent to the database in batches of 1,000, each of which takes only
a handful of round trips, so loading over a slow or distant connection isn't
much slower than loading locally. `--batch-size` changes the number.

Road geometry is stored in web Mercator, EPSG:3857, which tile servers can use
as is. Databases created before this used SRID 900913, which current PostGIS
versions don't treat as web Mercator, so roads loaded into them recently are
stored about 0.19° too far south. Run
[output-master/migrate-to-3857.sql](output-master/migrate-to-3857.sql) once on
such a database to fix those rows and move it to 3857, then set anything that
queries it in 900913, such as a tile server, to 3857.

### Purging changed tiles from Cloudflare

`curvature-output-postgis` prints the bounding box of what it changed, as
GeoJSON. `curvature-cloudflare-purge` reads such files and purges the tiles
under them from Cloudflare's cache, for a tile server that serves its tiles
at quadkey URLs, `https://<host>/v2/<tileset>/q/<quadkey>.<ext>` (as
tile.roadcurvature.com does):

    CLOUDFLARE_API_TOKEN=... bin/curvature-cloudflare-purge -v \
      --zone-id <zone id> --host tile.roadcurvature.com \
      postgis_updated--*.geojson

Every tile's quadkey starts with its parent's, so one prefix purge clears a
tile and everything under it. For each area it picks the deepest "cut" zoom
at which the area touches no more than 32 tiles (`--max-prefix-tiles`),
purges those with everything under them, and purges the few larger tiles at
shallower zooms one at a time, with the whole file name as the prefix. (A
purge by URL would miss the copies Cloudflare keeps for each `Origin`
header, which are the ones browsers get.) A small area gets a precise purge,
a country a handful of prefixes. Areas are widened by the half tile that
tiles draw beyond their edges. The tile sets and their zooms are in
[curvature/purge_tools.py](curvature/purge_tools.py); by default it purges all
of them, and `--tileset` (repeatable) limits it to some, such as
`--tileset v2/vector/gte1000 --tileset v2/vector/lt1000` right after a
database load, and `--tileset v2/raster/gte1000` once the rasters built from
it are in place. The token needs the
Cache Purge permission for the zone; `--dry-run` prints the purges instead.

### A test database in Docker

[`docker/postgis/`](docker/postgis/) builds a PostgreSQL 17 server with PostGIS
and runs `curvature.sql` the first time it starts. To run it locally:

    docker compose -f docker/postgis/compose.yaml up -d --build --wait

It listens on `127.0.0.1:5432`, and the database, user and password are all
`curvature`. Set `CURVATURE_DB_NAME`, `CURVATURE_DB_USER`,
`CURVATURE_DB_PASSWORD`, `CURVATURE_DB_BIND` or `CURVATURE_DB_PORT` to change
them. Then load some data, for example with the `to_postgis.sh` processing chain:

    ./processing_chains/to_postgis.sh -C -H 127.0.0.1 -D curvature -U curvature \
      -P curvature -S north-america/us/vermont vermont.osm.pbf

The data is kept in a Docker volume. Remove it to start over with an empty
database:

    docker compose -f docker/postgis/compose.yaml down --volumes

If `curvature.sql` fails partway through the first start, the container
restarts with an incomplete database and doesn't try again. Check
`docker compose -f docker/postgis/compose.yaml logs` for errors, then remove the
volume.

Running the tests
=================

Install the package with its test and PostGIS extras, then run pytest from the
root of the repository:

    pip install -e '.[test,postgis]'
    pytest

The tests of `curvature-output-postgis` against a real database are skipped
unless `CURVATURE_TEST_POSTGIS` is set to a libpq connection string for a
database with curvature's tables, such as the Docker one above. Each test loads
into a source of its own and deletes it afterwards, leaving other sources alone:

    CURVATURE_TEST_POSTGIS='host=127.0.0.1 port=5432 dbname=curvature user=curvature password=curvature' pytest

The tests of `curvature-prepare`, and of collecting the files it writes, need
[osmium-tool](https://osmcode.org/osmium-tool/). They are skipped when it isn't
installed, unless `CURVATURE_REQUIRE_OSMIUM` is set, as it is in CI, when they
fail instead.

`test/test_end_to_end.py` collects a small synthetic region each way
`curvature-collect` can (with and without `--buckets` and `--jobs`, and from the
original and the prepared file), runs the post processors of
`processing_chains/adams_default.sh` on each, and checks that they all give the
same roads. It also runs `adams_default.sh` itself. To compare the ways of
collecting on real data too, set `CURVATURE_TEST_EXTRACT` to an `.osm.pbf` file,
such as a Geofabrik extract:

    CURVATURE_TEST_EXTRACT=vermont-latest.osm.pbf pytest test/test_end_to_end.py

CI does this with the Andorra extract, downloaded at most once a week.

Change Log
==========

2.5.0 - 2021-03-24
------------------
* Postgres output now only stores highway, surface, smoothness, and maxspeed at
  the way-level rather than summed at the segment level. This dramatically
  reduces the number of tags stored in the database. Way-level details can also
  be more easily summed with statistics client-side.
* In addition to `ref`, way-joining now will use `official_ref`, `admin_ref`,
  `highway_ref`, or `highway_authority_ref` as the joining key.
  This fixes #65. Thanks to Pink Duck for reporting this issue affecting UK
  county roads.

**Upgrade note:** This release requires updating the PostGIS database structure
to remove the fk_highway, fk_surface, fk_maxspeed, and fk_smoothness columns
and their associated constraints from the curvature_segments table.
See `output-master/curvature.sql` for the new schema.

2.4.0 - 2021-03-17
------------------
* Add support for storing maxspeed tags in postgres output.
* Add support for storing smoothness tags in postgres output.

**Upgrade note:** This release requires updating the PostGIS database structure to support new fk_maxspeed and fk_smoothness columns.

Release contributors: Adam Franco

2.3.0 - 2020-12-02
------------------
* PostGIS output can now record the extent affected by updates.
* Now squashing curvature values for ways with certain tags (e.g. junction roundabout), near changes in oneway tags (to avoid "chained" modeling of roads from registering as curvy), and near nodes with certain tags (e.g. crossings, stop/yield signs, traffic signals, traffic-calming, etc)

Release contributors: Adam Franco

2.2.1 - 2020-10-08
------------------
* Many fixes to get tests working again. (Thanks, Daryl Matuszak)
* updates args to unpacker to comply with msgpack 1.0
* Use '{}'.format(x) instead of f'{x}' for compat. with Python 3.5 & 3.6.

Release contributors: Adam Franco, Daryl Matuszak

2.2.0 - 2017-02-06
------------------
* Add PostGIS output
* Fix string replace syntax in Python 3.5.
* Fix edge case where highway & surface tags contain non-ascii characters.
* Add post processors to setup.py
* Fix type error in Python 3.5. Wouldn't allow comparing `None > 0`.
* Update the tab-delimited output to work again after much neglect.
* Refactored AddSegmentLengthAndRadius to make the code more readable.
* Skip nodes with invalid location rather than failing.

Release contributors: Adam Franco, Fonsan

2.1.0 - 2016-12-07
------------------
Updated from Python 2.7 to Python 3.5. Also removed the dependency on the Python27-only
imposom.parser library in favor of the well-maintained Osmium PBF parsing library.
Python 2.7 is no longer supported by Curvature.

Release contributors: Adam Franco, Fonsan

2.0.0 - 2016-11-04
------------------
Curvature 2 is a complete rewrite of the program with a new stream-based processing model.
Curvature 1 was a single large Python program with many, many options. To add flexibility,
Curvature 2 is a collection of very small programs that each can modify the data-stream
in a limited way. These small programs can then be linked together in complex *processing chains*
that can be easily customized or reordered for performance or to achieve different results.

The piped MessagePack streams are the recommended way to build processing chains using this
release of Curvature. Additional pure-Python processing-chains are included as experimental
examples, however the API for configuring these may change in future releases.

For end-users, Curvature 2 now has improved KML output that distinguishes between
primary/secondary/motorway/known-paved roads and roads whose surface is unknown.
Tertiary/residential/unclassified roads without a `surface` tag will now render as
thinner and less opaque. These might be excellent roads, but if you like to stick to
asphalt, you might need to do some additional checking for these roads.
