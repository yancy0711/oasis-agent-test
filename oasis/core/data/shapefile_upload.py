"""Decode a single polygon Shapefile into the existing demand GeoJSON format."""
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

import geopandas as gpd

PARTS = {".shp", ".shx", ".dbf", ".prj", ".cpg"}
REQUIRED = {".shp", ".shx", ".dbf"}


def _unpack(name, entries, folder):
    stem = None
    suffixes = set()
    for filename, read in entries:
        path = PurePosixPath(filename.replace("\\", "/"))
        suffix = path.suffix.lower()
        if suffix not in PARTS:
            continue
        layer = str(path.with_suffix("")).casefold()
        if stem is None:
            stem = layer
        if layer != stem or suffix in suffixes:
            raise ValueError("Choose one Shapefile layer with matching component names.")
        suffixes.add(suffix)
        (folder / f"layer{suffix}").write_bytes(read())
    if not REQUIRED.issubset(suffixes):
        raise ValueError(f"{name} needs matching .shp, .shx, and .dbf files. Include .prj for the coordinate system.")


def shapefile_geojson(files):
    if not files:
        raise ValueError("Choose a Shapefile ZIP or its matching component files.")
    name = files[0][0]
    try:
        with TemporaryDirectory(prefix="oasis-shapefile-") as scratch:
            folder = Path(scratch)
            if len(files) == 1 and Path(name).suffix.lower() == ".zip":
                with ZipFile(BytesIO(files[0][1])) as archive:
                    entries = [item for item in archive.infolist() if not item.is_dir()
                               and PurePosixPath(item.filename).suffix.lower() in PARTS
                               and "__MACOSX" not in PurePosixPath(item.filename).parts]
                    if sum(item.file_size for item in entries) > 50 * 1024 * 1024:
                        raise ValueError("The Shapefile components must be 50 MiB or smaller after unzipping.")
                    _unpack(name, ((item.filename, lambda: archive.read(item)) for item in entries), folder)
            else:
                _unpack(name, ((filename, lambda: content) for filename, content in files), folder)
            frame = gpd.read_file(folder / "layer.shp", rows=5001)
    except (BadZipFile, OSError, RuntimeError) as exc:
        raise ValueError("Could not read the Shapefile. Check that the archive and its components are complete.") from exc
    if not 1 <= len(frame) <= 5000 or not frame.geom_type.isin(["Polygon", "MultiPolygon"]).all():
        raise ValueError("Choose a Shapefile with 1 to 5,000 polygon features.")
    has_crs = frame.crs is not None
    if has_crs:
        frame = frame.to_crs(4326)
    body = frame.to_json(drop_id=True)
    if len(body.encode("utf-8")) > 20 * 1024 * 1024:
        raise ValueError("The converted demand GeoJSON exceeds 20 MiB.")
    return {"geometry": json.loads(body), "epsg": 4326 if has_crs else None}
