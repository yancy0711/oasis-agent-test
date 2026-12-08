"""Nanshan census demand and WorldPop population helpers."""
from __future__ import annotations

import json
from math import ceil, floor, isfinite
from threading import Lock

import geopandas as gpd
import numpy as np
import requests
from shapely import make_valid, union_all
from shapely.geometry import box, mapping, shape

from oasis.core.cache import CACHE_DIR, atomic_write_text
from oasis.core.data.administrative import subdistricts

NAME = "Nanshan District, Shenzhen, China"
YEAR = 2022
RELATION = 5664195
BOUNDARY_URL = f"https://www.openstreetmap.org/relation/{RELATION}"
SOURCE = "OpenStreetMap boundary + WorldPop Global2 R2025A"
SOURCE_URL = "https://api.worldpop.org/v3/about"
CENSUS_YEAR = 2020
CENSUS_SOURCE = "Shenzhen 2020 Population Census and OpenStreetMap subdistricts"
CENSUS_URL = "https://tjj.sz.gov.cn/attachment/1/1540/1540105/10688160.pdf"
# Yearbook Table 1-1 population and Table 3-2 age 65+ counts for Nanshan.
_CENSUS = {
    "南头街道": (238_956, 12_218), "南山街道": (332_222, 14_057),
    "沙河街道": (165_707, 10_614), "蛇口街道": (151_687, 7_639),
    "招商街道": (131_962, 8_525), "粤海街道": (240_224, 13_108),
    "桃源街道": (247_503, 9_870), "西丽街道": (287_565, 7_466),
}
NOTES = (f"Eight street-level subdistricts from {BOUNDARY_URL}; "
         "2020 census population and age 65+ matched by subdistrict name to current OpenStreetMap polygons.")
_BOUNDARY_LOCK = Lock()


def _boundary():
    response = requests.get("https://nominatim.openstreetmap.org/lookup", params={
        "osm_ids": f"R{RELATION}", "format": "jsonv2", "polygon_geojson": 1,
        "polygon_threshold": 0.00003, "addressdetails": 1,
    }, headers={"User-Agent": "oasis-agent/0.1"}, timeout=(5, 15))
    response.raise_for_status()
    rows = response.json()
    if len(rows) != 1 or str(rows[0].get("osm_id")) != str(RELATION):
        raise ValueError("The registered Nanshan polygon was unavailable from OpenStreetMap.")
    geometry = make_valid(shape(rows[0]["geojson"]))
    if geometry.is_empty or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("The registered Nanshan geometry was not a district polygon.")
    west, south, east, north = geometry.bounds
    if not (113.6 <= west < east <= 114.15 and 22.15 <= south < north <= 22.8):
        raise ValueError("The Nanshan boundary was outside the expected study region.")
    return geometry


def _zones(boundary, grid_m, *, crs=None):
    series = gpd.GeoSeries([boundary], crs=4326)
    crs = crs or series.estimate_utm_crs()
    projected = series.to_crs(crs).iat[0]
    west, south, east, north = projected.bounds
    zones = []
    for x in range(floor(west / grid_m), ceil(east / grid_m)):
        for y in range(floor(south / grid_m), ceil(north / grid_m)):
            clipped = projected.intersection(box(x * grid_m, y * grid_m, (x + 1) * grid_m, (y + 1) * grid_m))
            if clipped.area <= 0:
                continue
            if clipped.geom_type == "GeometryCollection":
                clipped = union_all([part for part in clipped.geoms if part.area > 0])
            zones.append({"GEOID": f"grid-{x}-{y}", "geometry": clipped})
    return gpd.GeoDataFrame(zones, crs=crs).to_crs(4326)


def _population(zones: gpd.GeoDataFrame) -> tuple[list[float], list[float]]:
    features = [{"type": "Feature", "id": unit, "properties": {}, "geometry": mapping(geometry)}
                for unit, geometry in zip(zones["GEOID"], zones.geometry)]
    response = requests.post("https://api.worldpop.org/v3/batch", json={
        "features": {"type": "FeatureCollection", "features": features},
        "year": YEAR, "include": "agesex",
    }, timeout=(5, 35))
    response.raise_for_status()
    data = response.json()
    rows = data.get("features", [])
    by_id = {row.get("id"): row for row in rows}
    if data.get("data_year") != YEAR or len(rows) != len(zones) or set(by_id) != set(zones["GEOID"]):
        raise ValueError("WorldPop did not return all demand zones for the configured year.")
    totals, older = [], []
    for unit in zones["GEOID"]:
        row = by_id[unit]
        total = float(row["total_population"])
        if not isfinite(total) or total < 0:
            raise ValueError("WorldPop returned an invalid population estimate.")
        bands = {int(band["class"]): float(band["female"]) + float(band["male"])
                 for band in row.get("agesex_pyramid", [])}
        elderly = sum(bands[age] for age in (65, 70, 75, 80, 85, 90)) if {65, 70, 75, 80, 85, 90} <= bands.keys() else np.nan
        # WorldPop rounds each sex/age band independently.
        complete = abs(sum(bands.values()) - total) <= max(.25, .01 * total)
        totals.append(total)
        older.append(min(elderly, total) if complete and isfinite(elderly) and 0 <= elderly <= total + .25 else np.nan)
    return totals, older


def nanshan_boundary(*, cached_only: bool = False):
    folder = CACHE_DIR / "regional"
    path = folder / f"nanshan_osm_{RELATION}.geojson"
    with _BOUNDARY_LOCK:
        if path.is_file():
            return shape(json.loads(path.read_text(encoding="utf-8")))
        if cached_only:
            return None
        boundary = _boundary()
        atomic_write_text(path, json.dumps(mapping(boundary)))
        return boundary


def nanshan_data() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Match the complete census roster to live administrative polygons."""
    boundary = nanshan_boundary()
    frame = subdistricts(RELATION, boundary, CACHE_DIR / "regional", expected=set(_CENSUS))
    frame["total_population"], frame["elderly_population"] = zip(*frame.zone_name.map(_CENSUS))
    return gpd.GeoDataFrame(geometry=[boundary], crs=4326), frame
