"""ICESat-2 ATL08 fetcher: resumable, one granule at a time, storage-safe.

Pattern kept from the plains project: download ONE granule -> extract points -> save a small parquet
-> delete the raw HDF5. Safe to stop and restart: finished granules are skipped.

What is new for the Ghats
-------------------------
* The plains fetcher kept only h_te_best_fit and one flag. Terrain-aware filtering needs more fields
  (uncertainty, ATL08's own 100 m slope, photon counts, canopy height, cloud flags, beam strength).
* Field paths inside the HDF5 differ between product versions and the v7 user guide does not list them,
  so each field is FOUND BY NAME (search under land_segments) instead of hard-coding a path. Fields that
  cannot be found become NaN and are reported once in the log. Run scripts/smoke_tests/test_atl08_fields.py
  to print every dataset path in a real granule.
* Points are kept if they fall inside any region corridor (not just a bounding box).
* Thresholds are NOT applied here (they live in config/pipeline.yaml and are applied in
  etl/02_consolidate_icesat2.py), so you can change them without downloading again.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

import h5py
import numpy as np
import pandas as pd

from ghats_dem import config
from ghats_dem.io_utils import get_logger
from ghats_dem.regions import points_in_polygon

log = get_logger("icesat2")

GROUND_TRACKS = ("gt1l", "gt1r", "gt2l", "gt2r", "gt3l", "gt3r")
FILL_THRESHOLD = 1e30  # ATL08 marks invalid floats with ~3.4e38

# output column -> leaf dataset name searched under <gt>/land_segments
FIELD_SPECS: dict[str, str] = {
    "elevation_ref": "h_te_best_fit",
    "h_te_uncertainty": "h_te_uncertainty",
    "h_te_std": "h_te_std",
    "h_te_interp": "h_te_interp",
    "atl08_terrain_slope": "terrain_slope",
    "n_te_photons": "n_te_photons",
    "h_canopy": "h_canopy",
    "n_ca_photons": "n_ca_photons",
    "terrain_flg": "terrain_flg",
    "segment_landcover": "segment_landcover",
    "segment_snowcover": "segment_snowcover",
    "night_flag": "night_flag",
    "cloud_flag_atm": "cloud_flag_atm",
    "layer_flag": "layer_flag",
    "msw_flag": "msw_flag",
    "geoid": "geoid",
    "dem_h": "dem_h",
}
REQUIRED = ("latitude", "longitude", "elevation_ref")

OUTPUT_COLUMNS = (
    ["granule_id", "source_date", "source_year", "rgt", "cycle", "ground_track", "spot", "beam_strength", "latitude", "longitude"]
    + list(FIELD_SPECS.keys())
)

_GRANULE_RE = re.compile(r"ATL08_(\d{4})(\d{2})(\d{2})(\d{6})_(\d{4})(\d{2})(\d{2})_")


def parse_granule_id(native_id: str) -> dict:
    """ATL08_YYYYMMDDHHMMSS_TTTTCCSS_VVV_RR -> date, reference ground track (rgt) and cycle."""
    m = _GRANULE_RE.search(native_id)
    if not m:
        return {"source_date": None, "source_year": None, "rgt": None, "cycle": None}
    y, mo, d = m.group(1), m.group(2), m.group(3)
    return {"source_date": f"{y}-{mo}-{d}", "source_year": int(y), "rgt": int(m.group(5)), "cycle": int(m.group(6))}


# ----------------------------------------------------------------------------- login / search
def login():
    """Earthdata login. Order: environment variables (.env), saved ~/.netrc, then interactive (and remember)."""
    import earthaccess

    if config.EARTHDATA_USERNAME and config.EARTHDATA_PASSWORD:
        import os

        os.environ.setdefault("EARTHDATA_USERNAME", config.EARTHDATA_USERNAME)
        os.environ.setdefault("EARTHDATA_PASSWORD", config.EARTHDATA_PASSWORD)
        auth = earthaccess.login(strategy="environment")
        if auth.authenticated:
            return auth
    auth = earthaccess.login(strategy="netrc")
    if not auth.authenticated:
        auth = earthaccess.login(strategy="interactive", persist=True)
    if not auth.authenticated:
        raise RuntimeError("Earthdata authentication failed. Check EARTHDATA_USERNAME / EARTHDATA_PASSWORD in .env.")
    return auth


def search_granules(tiles: list[str], start: str, end: str, short_name: str = "ATL08", version: str | None = None) -> list:
    """Search tile by tile (1-degree boxes) and de-duplicate by native id: one granule can touch many tiles."""
    import earthaccess

    from ghats_dem.grid import make_tile_grid

    found: dict[str, object] = {}
    for i, t in enumerate(tiles, start=1):
        w, s, e, n = make_tile_grid(t, halo=0).core_bounds
        kw = dict(short_name=short_name, bounding_box=(w, s, e, n), temporal=(start, end), count=-1)
        if version:
            kw["version"] = version
        res = earthaccess.search_data(**kw)
        for g in res:
            found[g["meta"]["native-id"]] = g
        if i % 10 == 0 or i == len(tiles):
            log.info(f"  searched {i}/{len(tiles)} tiles, unique granules so far: {len(found)}")
    return [found[k] for k in sorted(found)]


# ----------------------------------------------------------------------------- HDF5 reading
def _find_dataset(group: h5py.Group, leaf: str) -> str | None:
    """Shallowest dataset named `leaf` anywhere below `group`."""
    hits: list[str] = []

    def visit(name, obj):
        if isinstance(obj, h5py.Dataset) and name.split("/")[-1] == leaf:
            hits.append(name)

    group.visititems(visit)
    if not hits:
        return None
    return sorted(hits, key=lambda p: (p.count("/"), p))[0]


def resolve_fields(group: h5py.Group) -> dict[str, str | None]:
    """Map every wanted column to a dataset path under land_segments (None if absent)."""
    fields = {"latitude": _find_dataset(group, "latitude"), "longitude": _find_dataset(group, "longitude")}
    for col, leaf in FIELD_SPECS.items():
        fields[col] = _find_dataset(group, leaf)
    return fields


def _beam_info(gt_group: h5py.Group) -> tuple[int | None, str]:
    spot = None
    for key in ("atlas_spot_number",):
        if key in gt_group.attrs:
            v = gt_group.attrs[key]
            v = v[0] if hasattr(v, "__len__") and not isinstance(v, (str, bytes)) else v
            try:
                spot = int(v if not isinstance(v, bytes) else v.decode())
            except Exception:  # noqa: BLE001
                spot = None
    strength = "unknown"
    if "atlas_beam_type" in gt_group.attrs:
        v = gt_group.attrs["atlas_beam_type"]
        v = v.decode() if isinstance(v, bytes) else str(v)
        v = v.lower()
        if "strong" in v:
            strength = "strong"
        elif "weak" in v:
            strength = "weak"
    if strength == "unknown" and spot is not None:
        strength = "strong" if spot in (1, 3, 5) else "weak"  # ATL08 v7 guide: strong = spots 1, 3, 5
    return spot, strength


def _clean(arr: np.ndarray) -> np.ndarray:
    if arr.dtype.kind == "f":
        arr = arr.astype(np.float64)
        arr[np.abs(arr) > FILL_THRESHOLD] = np.nan
    return arr


def extract_points_from_atl08(filepath, polygon, granule_id: str | None = None) -> tuple[pd.DataFrame, dict]:
    """All land segments of one granule that fall inside `polygon` (union of region corridors).

    Returns (points, missing_fields_report). No quality threshold is applied here.
    """
    granule_id = granule_id or Path(filepath).stem
    meta = parse_granule_id(granule_id)
    frames: list[pd.DataFrame] = []
    missing: dict[str, int] = {}

    with h5py.File(filepath, "r") as f:
        for gt in GROUND_TRACKS:
            if f"{gt}/land_segments" not in f:
                continue
            grp = f[f"{gt}/land_segments"]
            paths = resolve_fields(grp)
            if paths["latitude"] is None or paths["longitude"] is None or paths["elevation_ref"] is None:
                continue
            lat = grp[paths["latitude"]][:].astype(np.float64)
            lon = grp[paths["longitude"]][:].astype(np.float64)
            minx, miny, maxx, maxy = polygon.bounds
            cand = (lat >= miny) & (lat <= maxy) & (lon >= minx) & (lon <= maxx)
            if not cand.any():
                continue
            idx = np.where(cand)[0]
            inside = points_in_polygon(lon[idx], lat[idx], polygon)
            idx = idx[inside]
            if idx.size == 0:
                continue
            spot, strength = _beam_info(f[gt])
            data = {
                "granule_id": granule_id,
                "source_date": meta["source_date"],
                "source_year": meta["source_year"],
                "rgt": meta["rgt"],
                "cycle": meta["cycle"],
                "ground_track": gt,
                "spot": spot,
                "beam_strength": strength,
                "latitude": lat[idx],
                "longitude": lon[idx],
            }
            for col in FIELD_SPECS:
                p = paths.get(col)
                if p is None:
                    data[col] = np.full(idx.size, np.nan)
                    missing[col] = missing.get(col, 0) + 1
                else:
                    raw = grp[p][:]
                    data[col] = _clean(raw)[idx] if raw.shape[0] == lat.shape[0] else np.full(idx.size, np.nan)
            frames.append(pd.DataFrame(data))

    if not frames:
        return pd.DataFrame(columns=OUTPUT_COLUMNS), missing
    return pd.concat(frames, ignore_index=True)[OUTPUT_COLUMNS], missing


# ----------------------------------------------------------------------------- batch processing
def get_processed_granule_ids(interim_dir) -> set[str]:
    d = Path(interim_dir)
    return {p.stem for p in d.glob("*.parquet")} if d.exists() else set()


def process_single_granule(granule, interim_dir, raw_tmp_dir, polygon, max_retries: int = 3) -> int | None:
    """Download ONE granule, extract points, save a small parquet, delete the raw file. Returns the number of points (None = failed)."""
    import earthaccess

    gid = granule["meta"]["native-id"]
    out = Path(interim_dir) / f"{gid}.parquet"
    for attempt in range(1, max_retries + 1):
        try:
            files = earthaccess.download([granule], str(raw_tmp_dir))
            if not files:
                raise RuntimeError("download returned no files")
            raw = Path(files[0])
            df, missing = extract_points_from_atl08(raw, polygon, granule_id=gid)
            tmp = out.with_suffix(".part")
            df.to_parquet(tmp, index=False)
            tmp.replace(out)
            raw.unlink(missing_ok=True)
            if missing:
                log.warning(f"{gid}: fields not found in {sum(missing.values())} beam-groups: {sorted(missing)}")
            return len(df)
        except Exception as e:  # noqa: BLE001
            log.warning(f"  attempt {attempt}/{max_retries} failed for {gid}: {type(e).__name__}: {e}")
            if attempt < max_retries:
                time.sleep(5)
    log.error(f"  GIVING UP on {gid}")
    return None


def consolidate_all_points(interim_dir, final_path) -> pd.DataFrame | None:
    files = sorted(Path(interim_dir).glob("*.parquet"))
    if not files:
        log.warning("no per-granule files found to consolidate")
        return None
    dfs = [pd.read_parquet(f) for f in files]
    dfs = [d for d in dfs if len(d)]
    if not dfs:
        return None
    combined = pd.concat(dfs, ignore_index=True)
    before = len(combined)
    combined = combined.drop_duplicates(subset=["latitude", "longitude", "elevation_ref", "source_date"])
    if len(combined) != before:
        log.info(f"removed {before - len(combined):,} exact duplicate points")
    Path(final_path).parent.mkdir(parents=True, exist_ok=True)
    combined.to_parquet(final_path, index=False)
    log.info(f"saved {len(combined):,} points from {len(files)} granules -> {final_path}")
    return combined
