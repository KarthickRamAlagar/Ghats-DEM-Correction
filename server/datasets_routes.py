"""Datasets page: metadata of the layers behind the Tamil Nadu Maths DEM correction.

Every number is measured from disk when the server starts (file counts, sizes, row count of the golden dataset).
A layer whose folder is empty is listed with status "missing" instead of being hidden or shown as real.
Field shape matches what DatasetCard / MetadataInspector expect.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException

from paths import DATA_EXTERNAL, DATA_INTERIM, DATA_RAW, GOLDEN
from ghats_dem.extra_dem_features import golden_columns

router = APIRouter(prefix="/api/datasets", tags=["datasets"])
BBOX = "76.2, 8.0, 80.4, 13.6"      # W, S, E, N: Tamil Nadu
_cache: dict = {}


def _scan(path: Path, patterns=("*",)):
    if not path.exists():
        return 0, 0
    files = {f for p in patterns for f in path.rglob(p) if f.is_file()}
    return len(files), sum(f.stat().st_size for f in files)


def _size(b: int) -> str:
    return f"{b / 1e9:.2f} GB" if b >= 1e9 else f"{b / 1e6:.0f} MB" if b >= 1e6 else f"{max(b / 1e3, 0):.0f} KB"


def _golden():
    try:
        import pyarrow.parquet as pq
        f = pq.ParquetFile(GOLDEN)
        years = None
        if "source_year" in f.schema_arrow.names:
            col = f.read(columns=["source_year"]).column(0).to_pylist()
            years = (min(col), max(col))
        return f.metadata.num_rows, f.metadata.num_columns, years
    except Exception:
        return 0, 0, None


def _entry(i, name, sub, typ, provider, rows, folder, patterns, crs, res, lic, desc, dates, tags, schema, use, link=None):
    n, b = _scan(folder, patterns) if folder else (0, 0)
    ok = (n > 0) if folder else True
    return {
        "id": i, "name": name, "subtitle": sub, "type": typ, "provider": provider, "rows": rows,
        "sizeGB": _size(b) if folder else "-", "crs": crs, "status": "healthy" if ok else "missing",
        "updated": datetime.now().strftime("%Y-%m-%d"), "created": "-", "resolution": res, "license": lic,
        "author": {"name": provider, "organization": provider, "description": f"Original provider of {name}."},
        "description": desc, "boundingBox": BBOX, "dateRange": dates, "tags": tags + ["real-data"], "schema": schema,
        "granules": [], "granuleCount": n, "country": "IND", "use": use, "coverage": "Tamil Nadu (state boundary, small buffer)",
    }


def _build() -> dict:
    rows, cols, years = _golden()
    yr = f"{years[0]} -> {years[1]}" if years else "see source_year"
    r = f"{rows:,} golden rows" if rows else "golden dataset not built yet"
    ext = DATA_EXTERNAL
    d = {}
    d["icesat2-atl08"] = _entry("icesat2-atl08", "ICESat-2 ATL08", "Reference terrain heights", "Point cloud", "NASA / NSIDC", r,
        DATA_RAW / "icesat2", ("*.parquet",), "EPSG:4326", "100 m land segment", "Public domain (NASA data policy)",
        "Terrain height h_te_best_fit of 100 m land segments. This is the reference the correction is scored against; outlier segments are flagged, not deleted.",
        yr, ["lidar", "ground-truth"], [{"name": "elevation_ref", "type": "Float32", "unit": "m"}, {"name": "latitude", "type": "Float64", "unit": "deg"}, {"name": "longitude", "type": "Float64", "unit": "deg"}], "model")
    d["cartodem"] = _entry("cartodem", "CartoDEM", "The DEM being corrected", "DEM", "ISRO NRSC (Bhuvan / Bhoonidhi)", f"{rows:,} sampled points" if rows else "-",
        DATA_RAW / "cartodem", ("*.tif",), "EPSG:4326", "1 arc-second (about 30 m)", "ISRO data policy",
        "CartoDEM tiles. raw_z is the height read at each ICESat-2 point; the 18 terrain features are derived from the same tiles.", "Static baseline", ["dem", "baseline"],
        [{"name": "raw_z", "type": "Float32", "unit": "m"}, {"name": "slope_deg", "type": "Float32", "unit": "deg"}, {"name": "tri", "type": "Float32", "unit": "m"}], "model")
    d["copernicus-glo30"] = _entry("copernicus-glo30", "Copernicus DEM GLO-30", "Second, independent DEM", "DEM", "ESA / Airbus", f"{rows:,} sampled points" if rows else "-",
        DATA_RAW / "copernicus", ("*.tif",), "EPSG:4326", "30 m", "Copernicus open data licence",
        "Surface model used for the two-DEM features (cop_z, cop_minus_carto).", "Static baseline", ["dem", "second-dem"],
        [{"name": "cop_z", "type": "Float32", "unit": "m"}, {"name": "cop_minus_carto", "type": "Float32", "unit": "m"}], "model")
    for key, name, prov, lic, desc, col, tag in (
        ("aw", "ALOS AW3D30", "JAXA (via Microsoft Planetary Computer)", "JAXA terms: free to use with credit (not checked)", "Surface height at each point, a second independent 30 m map. A surface model: it includes treetops and roofs.", "aw_z", "surface"),
        ("nasa", "NASADEM", "NASA / USGS (via Microsoft Planetary Computer)", "Public domain (NASA data policy)", "Reprocessed SRTM 30 m height at each point.", "nasa_z", "srtm"),
        ("fab", "FABDEM V1-0", "University of Bristol", "CC BY-NC-SA 4.0 (non-commercial: fine for coursework, not for a product)", "Copernicus height with forest and buildings removed by a model, so it is closest to bare ground.", "fab_z", "bare-earth"),
    ):
        merged = (golden_columns(GOLDEN) or set()) >= {col}                  # a downloaded tile is not the same as a column in the golden dataset
        d[f"{key}-30m"] = _entry(f"{key}-30m", name, "Extra height map for the datum and fusion features", "DEM", prov, f"{rows:,} sampled points" if (rows and merged) else "not merged into the golden dataset",
            DATA_INTERIM / "dems_extra" / key, ("*.tif",), "EPSG:4326", "30 m", lic, desc, "Static baseline", ["dem", "global-height-map", tag],
            [{"name": col, "type": "Float32", "unit": "m"}], "model")
        if not merged:
            d[f"{key}-30m"]["status"] = "missing"                              # the card shows it as missing instead of healthy
    d["sentinel2"] = _entry("sentinel2", "Sentinel-2 L2A", "Optical bands and indices", "Raster", "Copernicus / ESA", f"{rows:,} sampled points" if rows else "-",
        DATA_RAW / "sentinel2", ("*.tif",), "EPSG:4326", "10 / 20 m", "Copernicus open data licence",
        "Dry-season median composite: bands B02-B12 plus NDVI, NDWI, NDMI, EVI, BSI and 3x3 neighbourhood statistics.", "Composite", ["optical", "vegetation"],
        [{"name": "ndvi", "type": "Float32", "unit": "index"}, {"name": "band_B08", "type": "Float32", "unit": "reflectance"}], "model")
    d["sentinel1"] = _entry("sentinel1", "Sentinel-1 GRD", "Radar backscatter", "Raster", "Copernicus / ESA", f"{rows:,} sampled points" if rows else "-",
        DATA_RAW / "sentinel1", ("*.tif",), "EPSG:4326", "30 m", "Copernicus open data licence",
        "VV and VH backscatter. Coverage may be partial; the missing share is shown in the EDA page.", "Composite", ["sar", "radar"],
        [{"name": "vv", "type": "Float32", "unit": "dB"}, {"name": "vh", "type": "Float32", "unit": "dB"}], "model")
    cat = [
        ("worldcover-2021", "ESA WorldCover 2021", "Land cover, 10 m", "Raster", "ESA", ext / "landcover", ("*.tif",), "10 m", "CC BY 4.0", "Land-cover classes; the six share features come from here.", "2021", ["landcover"], "model"),
        ("canopy-height", "Canopy height", "Canopy raster", "Raster", "ETH Zurich (Lang et al. 2023) / user supplied", ext / "canopy_height", ("*.tif",), "10 m", "CC BY 4.0", "Canopy height for the canopy-bias term of the physics model.", "2020", ["canopy"], "model"),
        ("worldpop-2020", "WorldPop 2020 population", "Constrained 100 m", "Raster", "WorldPop, University of Southampton", ext / "population", ("*.tif",), "100 m", "CC BY 4.0", "Modelled people per cell. Used by the SDG exposure step.", "2020", ["population", "exposure"], "sdg"),
        ("buildings", "Open Buildings (VIDA)", "Building footprints", "Vector", "VIDA / Source Cooperative", ext / "buildings", ("*.parquet",), "Footprint", "ODbL", "Google and Microsoft footprints as GeoParquet pieces. Footprints show buildings, not damage.", "2024", ["buildings", "exposure"], "sdg"),
        ("gfm-flood", "Copernicus GFM flood maps", "Observed flood extent", "Raster", "Copernicus / EODC", ext / "flood_observed", ("*.tif",), "20 m", "Free (terms not checked)", "Observed flood extent, exclusion mask and advisory flags. Weak under dense vegetation, in cities and on flat sand.", "2019-2025, June-December", ["flood", "observed"], "sdg"),
        ("chirps-rain", "CHIRPS daily rainfall", "Rain for flood events", "Raster", "UCSB Climate Hazards Center", ext / "rainfall", ("*.npz", "*.tif"), "0.05 deg", "Open (terms not checked)", "Daily rainfall for flood-event context.", "2007-2025, June-December", ["rainfall"], "sdg"),
        ("glofas", "GloFAS river discharge", "Historical reanalysis", "NetCDF", "Copernicus Emergency Management Service", ext / "glofas", ("*.nc",), "0.05 deg", "Copernicus licence", "River discharge for the river-flood frequency step.", "2005-2024", ["river", "discharge"], "sdg"),
        ("osm", "OpenStreetMap features", "Roads, schools, hospitals, waterways", "Vector", "OpenStreetMap contributors", ext / "osm", ("*.json",), "Vector", "ODbL", "Mapped features. Schools and clinics are thin: call counts 'mapped in OpenStreetMap'.", "Snapshot", ["osm", "infrastructure"], "sdg"),
        ("boundaries", "geoBoundaries districts", "State and district polygons", "Vector", "geoBoundaries", ext / "boundaries", ("*.geojson",), "Polygon", "Open (terms not checked)", "ADM1 and ADM2 polygons used to join crop, health and relief figures.", "Current release", ["boundaries"], "sdg"),
        ("landslides", "NASA Global Landslide Catalog", "Landslide events", "Table", "NASA", ext / "landslides", ("*.csv",), "n/a", "Open (terms not checked)", "Reported landslide events: reported, not a complete inventory.", "Catalogue", ["landslide"], "sdg"),
        ("crops-apy", "District crops (APY)", "Area, production, yield", "Table", "India Data Portal / DES, MoA&FW", ext / "crops", ("*.csv",), "n/a", "ODC Attribution", "District crop table: area, production and yield by crop, season and year.", "As published", ["crops", "exposure"], "sdg"),
        ("health-nin", "Health facilities (NIN)", "Facility list", "Table", "data.gov.in", ext / "health_facilities", ("*.csv",), "n/a", "data.gov.in terms (not checked)", "Facility list; a dated snapshot.", "Snapshot", ["health"], "sdg"),
        ("relief-norms", "SDRF/NDRF relief norms", "MHA norms", "Document", "Ministry of Home Affairs, Government of India", ext / "costs_norms", ("*.pdf",), "n/a", "Public document", "Items and norms of assistance used for relief costing.", "As on disk", ["norms", "costs"], "sdg"),
    ]
    for i, name, sub, typ, prov, folder, pat, res, lic, desc, dates, tags, use in cat:
        d[i] = _entry(i, name, sub, typ, prov, "measured from disk", folder, pat, "EPSG:4326" if typ in ("Raster", "Vector", "NetCDF") else "n/a", res, lic, desc, dates, tags, [], use)
    return d


def _load() -> dict:
    if not _cache:
        _cache.update(_build())
    return _cache


@router.get("")
def list_datasets():
    return list(_load().values())


@router.get("/{dataset_id}")
def get_dataset(dataset_id: str):
    d = _load().get(dataset_id)
    if not d:
        raise HTTPException(status_code=404, detail=f"Unknown dataset: {dataset_id}")
    return d
