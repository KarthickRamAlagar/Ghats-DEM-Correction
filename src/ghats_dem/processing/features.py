"""Feature computation for ONE tile (halo included, so there is no edge error).

Features are chosen because they carry PHYSICAL meaning for DEM error, not because a model likes them:

  terrain      raw_z, grad_east, grad_north (the linear terms of the horizontal-shift model: dh ~ gx*dx + gy*dy + dz),
               slope_deg, tan_slope, aspect_sin/cos, curvature (profile, plan), TRI, TPI, local relief, local means
  optical      6 reflectance bands + NDVI, NDWI, NDMI, EVI, BSI (vegetation, moisture, bare ground)   [canopy proxy]
  land cover   tree/shrub/grass/crop/built/water fractions and the dominant class (WorldCover)
  two DEMs     cop_z, cop_minus_carto (where two independent DEMs disagree, one is probably wrong)
  radar        vv, vh, vv_vh_ratio (optional)
  canopy       canopy_h (optional, user-supplied raster)

Everything is a pure function of arrays, so it is unit-tested on synthetic terrain with known answers.
"""
from __future__ import annotations

import numpy as np

from ghats_dem import geo
from ghats_dem.grid import TileGrid

GROUPS = {
    "terrain": ["raw_z", "grad_east", "grad_north", "slope_deg", "tan_slope", "aspect_sin", "aspect_cos",
                "profile_curvature", "plan_curvature", "tri", "tpi_5", "tpi_15", "relief_5x5", "relief_15x15",
                "elev_mean_3x3", "elev_std_3x3", "slope_mean_5x5", "slope_std_5x5"],
    "optical": ["band_B02", "band_B03", "band_B04", "band_B08", "band_B11", "band_B12",
                "ndvi", "ndwi", "ndmi", "evi", "bsi", "ndvi_mean_3x3", "ndvi_std_3x3", "s2_nobs"],
    "land_cover": ["wc_tree_frac", "wc_shrub_frac", "wc_grass_frac", "wc_crop_frac", "wc_built_frac",
                   "wc_water_frac", "wc_class"],
    "two_dems": ["cop_z", "cop_minus_carto"],
    "radar": ["vv", "vh", "vv_vh_ratio"],
    "canopy": ["canopy_h"],
}


def _ratio(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        out = num / den
    return np.where(np.isfinite(out), out, np.nan).astype(np.float32)


def topographic_features(dem: np.ndarray, grid: TileGrid) -> dict[str, np.ndarray]:
    dem = dem.astype(np.float64)
    dx, dy = geo.cell_size_m(grid.row_lats(), grid.pixel_deg)
    dx = dx[:, None]
    zfill = np.where(np.isfinite(dem), dem, np.nanmean(dem) if np.isfinite(dem).any() else 0.0)
    gx, gy = geo.horn_gradients(zfill, dx, dy)
    bad = ~np.isfinite(dem)
    # invalidate any pixel whose 3x3 neighbourhood touches no-data (edges of coastlines / gaps)
    near_bad = _dilate(bad)
    slope, aspect = geo.slope_aspect(gx, gy)
    prof, plan = geo.zevenbergen_thorne_curvature(zfill, dx, dy)
    tri = geo.riley_tri(zfill)
    m3 = geo.nan_mean_filter(dem, 3)
    s3 = geo.nan_std_filter(dem, 3)
    slope_nan = np.where(near_bad, np.nan, slope)
    out = {
        "raw_z": dem,
        "grad_east": gx, "grad_north": gy,
        "slope_deg": slope, "tan_slope": np.tan(np.radians(slope)),
        "aspect_sin": np.sin(np.radians(aspect)), "aspect_cos": np.cos(np.radians(aspect)),
        "profile_curvature": prof, "plan_curvature": plan,
        "tri": tri,
        "tpi_5": dem - geo.nan_mean_filter(dem, 5),
        "tpi_15": dem - geo.nan_mean_filter(dem, 15),
        "relief_5x5": geo.local_relief(dem, 5),
        "relief_15x15": geo.local_relief(dem, 15),
        "elev_mean_3x3": m3, "elev_std_3x3": s3,
        "slope_mean_5x5": geo.nan_mean_filter(slope_nan, 5),
        "slope_std_5x5": geo.nan_std_filter(slope_nan, 5),
    }
    for k in ("grad_east", "grad_north", "slope_deg", "tan_slope", "aspect_sin", "aspect_cos",
              "profile_curvature", "plan_curvature", "tri"):
        out[k] = np.where(near_bad, np.nan, out[k])
    return {k: v.astype(np.float32) for k, v in out.items()}


def _dilate(mask: np.ndarray) -> np.ndarray:
    from scipy import ndimage

    return ndimage.binary_dilation(mask, structure=np.ones((3, 3), bool))


def optical_features(bands: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """bands: B02,B03,B04,B08,B11,B12 as surface reflectance (0-1), NaN where cloudy/invalid; optional 's2_nobs'."""
    blue, green, red, nir, sw1 = (bands[k].astype(np.float32) for k in ("B02", "B03", "B04", "B08", "B11"))
    ndvi = _ratio(nir - red, nir + red)
    out = {f"band_{b}": bands[b].astype(np.float32) for b in ("B02", "B03", "B04", "B08", "B11", "B12")}
    out.update({
        "ndvi": ndvi,
        "ndwi": _ratio(green - nir, green + nir),
        "ndmi": _ratio(nir - sw1, nir + sw1),
        "evi": np.clip(_ratio(2.5 * (nir - red), nir + 6 * red - 7.5 * blue + 1.0), -1.0, 2.0),
        "bsi": _ratio((sw1 + red) - (nir + blue), (sw1 + red) + (nir + blue)),
        "ndvi_mean_3x3": geo.nan_mean_filter(ndvi, 3).astype(np.float32),
        "ndvi_std_3x3": geo.nan_std_filter(ndvi, 3).astype(np.float32),
    })
    if "s2_nobs" in bands:
        out["s2_nobs"] = bands["s2_nobs"].astype(np.float32)
    return out


def build_tile_features(grid: TileGrid, dem: np.ndarray, cop: np.ndarray | None = None, s2: dict | None = None,
                        wc: dict | None = None, s1: dict | None = None, canopy: np.ndarray | None = None
                        ) -> dict[str, np.ndarray]:
    """Compose every available layer into the named feature stack (order follows GROUPS)."""
    feats = topographic_features(dem, grid)
    if s2:
        feats.update(optical_features(s2))
    if wc:
        feats.update({k: v.astype(np.float32) for k, v in wc.items()})
    if cop is not None:
        feats["cop_z"] = cop.astype(np.float32)
        feats["cop_minus_carto"] = (cop - dem).astype(np.float32)
    if s1:
        feats["vv"], feats["vh"] = s1["vv"].astype(np.float32), s1["vh"].astype(np.float32)
        feats["vv_vh_ratio"] = (s1["vv"] - s1["vh"]).astype(np.float32)  # ratio in dB = difference
    if canopy is not None:
        feats["canopy_h"] = canopy.astype(np.float32)
    order = [n for g in GROUPS.values() for n in g if n in feats]
    return {n: feats[n] for n in order}


def feature_group(name: str) -> str:
    for g, names in GROUPS.items():
        if name in names:
            return g
    return "other"
