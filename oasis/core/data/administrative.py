"""OpenStreetMap administrative demand polygons for mainland China."""
from collections import Counter
import json
import os
from threading import Lock

import geopandas as gpd
from shapely import union_all
from shapely.geometry import LineString
from shapely.ops import polygonize_full

from oasis.core.cache import atomic_write_text
from oasis.core.data.overpass import DEFAULT_ENDPOINTS, OverpassUnavailable, _fetch_payload, payload_error
from oasis.core.data.place_names import latin_place_name

_LOCK = Lock()
_BOUNDARY_ENDPOINTS = [*reversed(DEFAULT_ENDPOINTS), "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]


def _rings(element, role):
    lines = []
    for member in element.get("members", []):
        if member.get("role") != role:
            continue
        nodes = member.get("geometry", [])
        if len(nodes) < 2:
            raise ValueError(f"OSM relation {element['id']} has an incomplete {role} member.")
        lines.append(LineString([(point["lon"], point["lat"]) for point in nodes]))
    polygons, cuts, dangles, invalid = polygonize_full(lines)
    if not (cuts.is_empty and dangles.is_empty and invalid.is_empty):
        raise ValueError(f"OSM relation {element['id']} has an unclosed or invalid {role} ring.")
    return union_all(list(polygons.geoms))


def _polygons(geometry):
    if geometry.geom_type == "GeometryCollection":
        return union_all([part for part in geometry.geoms if part.area > 0])
    return geometry


def _frame(payload, boundary, expected):
    if error := payload_error(payload):
        raise ValueError(error)
    rows = []
    for element in payload["elements"]:
        tags = element.get("tags", {})
        if (element.get("type") != "relation" or tags.get("boundary") != "administrative"
                or tags.get("admin_level") != "8"):
            continue
        name = tags.get("name:zh-Hans") or tags.get("name:zh") or tags.get("name")
        if expected is not None and name not in expected:
            continue
        outer = _rings(element, "outer")
        polygon = outer.difference(_rings(element, "inner"))
        if polygon.is_empty or not polygon.is_valid:
            raise ValueError(f"OSM relation {element['id']} has no valid subdistrict polygon.")
        inside = _polygons(polygon.intersection(boundary))
        if inside.area <= .5 * polygon.area:
            continue
        rows.append({"GEOID": f"osm-relation-{element['id']}", "zone_name": name or f"OSM {element['id']}",
                     "zone_name_latin": latin_place_name(name or "", tags.get("name:en"), tags.get("name:zh-Latn"),
                                                        tags.get("name:zh_pinyin"), mandarin=True),
                     "geometry": inside})
    counts = Counter(row["zone_name"] for row in rows)
    if expected is not None and counts != Counter(expected):
        missing = sorted(set(expected) - counts.keys())
        raise ValueError(f"Could not match the eight Nanshan census subdistricts to OSM. Missing: {', '.join(missing) or 'none'}.")
    if not rows:
        raise ValueError("OpenStreetMap returned no mapped subdistrict polygons for this boundary.")
    frame = gpd.GeoDataFrame(rows, crs=4326).sort_values("GEOID").reset_index(drop=True)
    area = frame.geometry.union_all().area
    overlap = sum(polygon.area for polygon in frame.geometry) - area
    if frame.GEOID.duplicated().any() or overlap > .001 * area:
        raise ValueError("The OpenStreetMap subdistrict polygons overlap or repeat.")
    return frame


def subdistricts(relation_id, boundary, cache_dir, *, expected=None):
    """Read only real level-8 relations. Publish a cache only after geometry checks."""
    relation_id = int(relation_id)
    key = f"osm_subdistricts_v1_{relation_id}"
    path = cache_dir / f"{key}.json"
    query = (f"[out:json][timeout:45];rel({relation_id});map_to_area->.study;"
             'rel(area.study)["boundary"="administrative"]["admin_level"="8"];out geom;')
    with _LOCK:
        cached = path.is_file()
        try:
            if cached:
                payload = json.loads(path.read_text(encoding="utf-8"))
            else:
                endpoint = os.getenv("OASIS_OVERPASS_URL")
                payload = _fetch_payload([endpoint] if endpoint else _BOUNDARY_ENDPOINTS, query, key, 50,
                                         lambda: None, method="GET")
            frame = _frame(payload, boundary, expected)
        except (OverpassUnavailable, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{exc} Try another district or upload authoritative demand polygons in Data.") from exc
        if not cached:
            atomic_write_text(path, json.dumps(payload, ensure_ascii=False))
    return frame
