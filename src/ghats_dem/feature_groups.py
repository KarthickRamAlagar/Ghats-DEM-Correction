"""Feature groups, readable names and one-line meanings for the EDA page, the Ask-your-data schema prompt and the server.
Built from the golden-dataset feature groups (processing/features.py) and the column descriptions (feature_dictionary.py), so there is one source of truth."""
from __future__ import annotations

from ghats_dem import config
from ghats_dem.feature_dictionary import describe
from ghats_dem.processing.features import GROUPS

FEATURE_GROUPS = {
    "terrain": {"label": "Terrain shape", "description": "How steep, curved and rugged the ground is. Rugged terrain is where DEM errors are usually worst, and the physics terms (horizontal shift) live here."},
    "optical": {"label": "Optical bands and indices", "description": "Sentinel-2 reflectance and vegetation, water and soil indices: what the surface looks like from above."},
    "land_cover": {"label": "Land cover", "description": "ESA WorldCover shares of tree, shrub, grass, crop, built-up and water inside each 30 m cell."},
    "two_dems": {"label": "Second DEM (Copernicus)", "description": "Copernicus GLO-30 height and its difference from CartoDEM: a free signal about local error."},
    "radar": {"label": "Radar (Sentinel-1)", "description": "Radar backscatter: rough versus smooth surfaces, independent of cloud and shadow."},
    "canopy": {"label": "Canopy", "description": "Canopy height from the user-supplied raster. The canopy-bias term of the physics model uses it."},
    "target": {"label": "Target (what we correct)", "description": "How wrong CartoDEM is: elevation_ref minus raw_z. Corrected DEM = raw_z + predicted error."},
}

NAMES = {
    "raw_z": "CartoDEM height", "grad_east": "Gradient east", "grad_north": "Gradient north", "slope_deg": "Slope", "tan_slope": "Tangent of slope",
    "aspect_sin": "Aspect (sine)", "aspect_cos": "Aspect (cosine)", "profile_curvature": "Profile curvature", "plan_curvature": "Plan curvature",
    "tri": "Terrain ruggedness index", "tpi_5": "Topographic position (5x5)", "tpi_15": "Topographic position (15x15)",
    "relief_5x5": "Local relief (5x5)", "relief_15x15": "Local relief (15x15)", "elev_mean_3x3": "Mean height (3x3)", "elev_std_3x3": "Height spread (3x3)",
    "slope_mean_5x5": "Mean slope (5x5)", "slope_std_5x5": "Slope spread (5x5)",
    "ndvi": "NDVI", "ndwi": "NDWI", "ndmi": "NDMI", "evi": "EVI", "bsi": "Bare soil index", "ndvi_mean_3x3": "Mean NDVI (3x3)", "ndvi_std_3x3": "NDVI spread (3x3)",
    "s2_nobs": "Sentinel-2 observations", "wc_tree_frac": "Tree share", "wc_shrub_frac": "Shrub share", "wc_grass_frac": "Grass share", "wc_crop_frac": "Crop share",
    "wc_built_frac": "Built-up share", "wc_water_frac": "Water share", "wc_class": "Land-cover class",
    "cop_z": "Copernicus DEM height", "cop_minus_carto": "Copernicus minus CartoDEM", "vv": "Radar VV", "vh": "Radar VH", "vv_vh_ratio": "Radar VV/VH ratio",
    "canopy_h": "Canopy height", config.TARGET_COLUMN: "Elevation error (target)",
}


def _full_name(c: str) -> str:
    if c in NAMES:
        return NAMES[c]
    if c.startswith("band_B"):
        return f"Sentinel-2 band {c[5:]}"
    return c.replace("_", " ").capitalize()


def _meaning(c: str) -> str:
    unit, src, m = describe(c)
    if m:
        return m + (f" ({unit}, {src})" if unit and src else "")
    return "Derived feature from the Sentinel-2 / terrain stack."


FEATURE_DICTIONARY: dict[str, dict] = {}
for _g, _names in GROUPS.items():
    for _n in _names:
        FEATURE_DICTIONARY[_n] = {"group": _g, "full_name": _full_name(_n), "meaning": _meaning(_n)}
FEATURE_DICTIONARY[config.TARGET_COLUMN] = {"group": "target", "full_name": NAMES[config.TARGET_COLUMN], "meaning": describe(config.TARGET_COLUMN)[2]}


def get_features_by_group(group_key: str) -> dict[str, dict]:
    return {k: v for k, v in FEATURE_DICTIONARY.items() if v["group"] == group_key}


def get_all_group_keys() -> list[str]:
    return list(FEATURE_GROUPS)
