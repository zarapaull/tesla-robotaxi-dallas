"""Build the OpenStreetMap road network and difficulty features from a Geofabrik file.

Why a file and not the Overpass API: the public Overpass servers were overloaded or
broken in Dec 2026 (the old osmnx.graph_from_polygon version of this script was
removed for that reason). Geofabrik publishes the whole state of Texas as one
.osm.pbf file, which we download once (about 730 MB) and read locally with pyosmium.

Outputs, all in data/raw/osm/ (gitignored) and skipped if already there:
  texas-latest.osm.pbf  the raw download
  drive_3counties.osm   drivable ways of the study area (OSM XML, intermediate)
  drive.graphml         the road graph that src/clean/osm.py reads
  features.gpkg         layers signals, schools, construction

Run from the project root:  python -m src.download.osm
"""

import time
from pathlib import Path

import geopandas as gpd
import osmium
import osmium.osm.mutable
import osmnx as ox
import pandas as pd
import requests
from shapely.geometry import LineString, Point
from shapely.prepared import prep

from src.download.counties import load_study_counties

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "osm"
PBF_URL = "https://download.geofabrik.de/north-america/us/texas-latest.osm.pbf"
PBF_PATH = RAW_DIR / "texas-latest.osm.pbf"
DRIVE_XML_PATH = RAW_DIR / "drive_3counties.osm"
GRAPH_PATH = RAW_DIR / "drive.graphml"
FEATURES_PATH = RAW_DIR / "features.gpkg"

BBOX_BUFFER_DEGREES = 0.02  # ~2 km, so roads just outside the border still connect

# Road types a car may drive on. This approximates osmnx's network_type="drive"
# filter; like osmnx it leaves out "service" roads (parking aisles, driveways).
DRIVABLE_HIGHWAYS = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
    "residential", "living_street", "road",
    "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link",
}


def download_pbf(url=PBF_URL, dest=PBF_PATH):
    """Download the Texas extract once; skip if we already have it.

    We stream into a .part file and rename at the end, so a half-finished
    download is never mistaken for a complete one.
    """
    dest = Path(dest)
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    with requests.get(url, stream=True, timeout=60) as response:
        response.raise_for_status()
        with open(part, "wb") as file:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                file.write(chunk)
    part.rename(dest)
    return dest


def study_area():
    """Return the 3 counties merged into one polygon (lat/lng)."""
    return load_study_counties().union_all()


def padded_bbox(area, buffer=BBOX_BUFFER_DEGREES):
    """(west, south, east, north) of the area plus a small buffer: a cheap first filter."""
    west, south, east, north = area.bounds
    return west - buffer, south - buffer, east + buffer, north + buffer


def in_bbox(lon, lat, bbox):
    west, south, east, north = bbox
    return west <= lon <= east and south <= lat <= north


def is_drivable(tags):
    """True if a way's tags describe a road ordinary cars may use. tags: dict-like with .get()."""
    if tags.get("highway") not in DRIVABLE_HIGHWAYS:
        return False
    if tags.get("access") in ("private", "no"):
        return False
    if tags.get("motor_vehicle") == "no" or tags.get("motorcar") == "no":
        return False
    if tags.get("area") == "yes":  # a pedestrian-style plaza, not a road line
        return False
    return True


def collect_drivable(pbf_path, bbox):
    """Read the PBF once; return (ways, node_coords, signal_ids) for the bbox.

    ways: list of (way_id, [node ids], {tags}) for drivable ways touching the bbox.
    node_coords: {node_id: (lon, lat)} for every node of those ways.
    signal_ids: ids of traffic-signal nodes seen inside the bbox.
    A PBF lists all nodes before ways, so nodes' locations are stored first
    (with_locations) and available when the ways arrive. One pass is enough
    because we keep the coordinates we need instead of re-reading the file.
    """
    ways, node_coords, signal_ids = [], {}, set()
    reader = (
        osmium.FileProcessor(str(pbf_path), osmium.osm.NODE | osmium.osm.WAY)
        .with_locations()
        .with_filter(osmium.filter.KeyFilter("highway"))
    )
    for obj in reader:
        if obj.is_node():
            if obj.tags.get("highway") == "traffic_signals" and in_bbox(obj.lon, obj.lat, bbox):
                signal_ids.add(obj.id)
            continue
        if not is_drivable(obj.tags):
            continue
        coords = [(n.ref, n.lon, n.lat) for n in obj.nodes if n.location.valid()]
        if len(coords) < 2 or not any(in_bbox(lon, lat, bbox) for _, lon, lat in coords):
            continue
        ways.append((obj.id, [ref for ref, _, _ in coords], dict(obj.tags)))
        for ref, lon, lat in coords:
            node_coords[ref] = (lon, lat)
    return ways, node_coords, signal_ids


def write_osm_xml(ways, node_coords, signal_ids, out_path):
    """Write the collected ways and nodes as an OSM XML file osmnx can read."""
    writer = osmium.SimpleWriter(str(out_path))
    try:
        # Nodes first, in id order, as the OSM format expects.
        for node_id in sorted(node_coords):
            lon, lat = node_coords[node_id]
            tags = {"highway": "traffic_signals"} if node_id in signal_ids else {}
            writer.add_node(osmium.osm.mutable.Node(id=node_id, location=(lon, lat), tags=tags))
        for way_id, refs, tags in sorted(ways, key=lambda w: w[0]):
            writer.add_way(osmium.osm.mutable.Way(id=way_id, nodes=refs, tags=tags))
    finally:
        writer.close()


def extract_drive_xml(pbf_path, area, out_path=DRIVE_XML_PATH):
    """PBF -> OSM XML with only drivable ways near the study area (and their nodes)."""
    out_path = Path(out_path)
    ways, node_coords, signal_ids = collect_drivable(pbf_path, padded_bbox(area))
    print(f"  {len(ways):,} drivable ways, {len(node_coords):,} nodes")
    write_osm_xml(ways, node_coords, signal_ids, out_path)
    return out_path


def build_drive_graph(pbf_path=PBF_PATH, area=None, dest=GRAPH_PATH, xml_path=DRIVE_XML_PATH):
    """PBF -> drive.graphml clipped to the 3-county polygon; skip if cached."""
    dest = Path(dest)
    if dest.exists():
        return dest
    area = study_area() if area is None else area
    if not Path(xml_path).exists():
        extract_drive_xml(pbf_path, area, xml_path)
    # simplify=True merges bends into one edge between intersections, like the old pipeline.
    graph = ox.graph_from_xml(xml_path, simplify=True, retain_all=False)
    graph = ox.truncate.truncate_graph_polygon(graph, area)  # clip to the county union
    ox.save_graphml(graph, dest)
    return dest


def centroid_of_nodes(coords):
    """Average (lon, lat) of a way's nodes.

    Simplification: a school building's centroid is taken as the plain mean of its
    corner nodes, which is fine for small buildings (error of a few meters).
    """
    return Point(sum(c[0] for c in coords) / len(coords), sum(c[1] for c in coords) / len(coords))


def collect_features(pbf_path, bbox):
    """Read the PBF once; return lists of row dicts for signals, schools, construction."""
    rows = {"signals": [], "schools": [], "construction": []}
    reader = (
        osmium.FileProcessor(str(pbf_path), osmium.osm.NODE | osmium.osm.WAY)
        .with_locations()
        .with_filter(osmium.filter.KeyFilter("highway", "amenity"))
    )
    for obj in reader:
        tags = obj.tags
        element = "node" if obj.is_node() else "way"
        name = tags.get("name")
        if obj.is_node():
            if not in_bbox(obj.lon, obj.lat, bbox):
                continue
            point = Point(obj.lon, obj.lat)
            if tags.get("highway") == "traffic_signals":
                rows["signals"].append({"element": element, "id": obj.id, "highway": "traffic_signals", "name": name, "geometry": point})
            elif tags.get("amenity") == "school":
                rows["schools"].append({"element": element, "id": obj.id, "amenity": "school", "name": name, "geometry": point})
            continue
        is_school = tags.get("amenity") == "school"
        is_construction = tags.get("highway") == "construction"
        if not (is_school or is_construction):
            continue
        coords = [(n.lon, n.lat) for n in obj.nodes if n.location.valid()]
        if not coords or not any(in_bbox(lon, lat, bbox) for lon, lat in coords):
            continue
        if is_school:
            rows["schools"].append({"element": element, "id": obj.id, "amenity": "school", "name": name, "geometry": centroid_of_nodes(coords)})
        elif len(coords) >= 2:
            rows["construction"].append({"element": element, "id": obj.id, "highway": "construction", "name": name, "geometry": LineString(coords)})
    return rows


def extract_features(pbf_path=PBF_PATH, area=None, dest=FEATURES_PATH):
    """PBF -> features.gpkg (signals, schools, construction), clipped to the area; skip if cached."""
    dest = Path(dest)
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    area = study_area() if area is None else area
    rows = collect_features(pbf_path, padded_bbox(area))
    inside = prep(area)  # prepared geometry makes thousands of "intersects" tests fast
    for layer, layer_rows in rows.items():
        columns = ["element", "id", "highway" if layer != "schools" else "amenity", "name", "geometry"]
        frame = pd.DataFrame(layer_rows, columns=columns)
        # Keep features that touch the counties (a construction line crossing the
        # border is kept whole rather than cut: a tiny simplification).
        frame = frame[[inside.intersects(g) for g in frame["geometry"]]]
        features = gpd.GeoDataFrame(frame, geometry="geometry", crs="EPSG:4326")
        features.to_file(dest, layer=layer, driver="GPKG")
        print(f"  {layer}: {len(features):,} features")
    return dest


def main():
    start = time.time()
    area = study_area()
    print("PBF:", download_pbf())
    if not GRAPH_PATH.exists():
        print("Building drive graph...")
    print(build_drive_graph(PBF_PATH, area))
    if not FEATURES_PATH.exists():
        print("Extracting features...")
    print(extract_features(PBF_PATH, area))
    print(f"Done in {time.time() - start:.0f}s")


if __name__ == "__main__":
    main()
