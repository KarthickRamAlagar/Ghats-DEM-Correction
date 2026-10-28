"""What every golden-dataset column means, its unit and its source. Used by eda/feature_dictionary.py to write docs/data_dictionary.md."""
from __future__ import annotations

DESCRIPTIONS: dict[str, tuple[str, str, str]] = {  # column: (unit, source, meaning)
    "elevation_ref": ("m", "ICESat-2 ATL08", "Terrain height of the 100 m land segment (h_te_best_fit): the reference we trust."),
    "elevation_error_signed": ("m", "derived", "elevation_ref - raw_z. Positive = CartoDEM too low. THE TARGET. Corrected DEM = raw_z + predicted error."),
    "raw_z": ("m", "CartoDEM", "CartoDEM height at the point's pixel (the DEM being corrected)."),
    "grad_east": ("m/m", "CartoDEM", "Horn east gradient dz/dx, latitude-aware pixel size. Linear term of the Nuth-Kaab horizontal-shift model."),
    "grad_north": ("m/m", "CartoDEM", "Horn north gradient dz/dy. With grad_east: dh = dx*gx + dy*gy + dz."),
    "slope_deg": ("deg", "CartoDEM", "Slope angle atan(sqrt(gx^2+gy^2))."),
    "tan_slope": ("m/m", "CartoDEM", "tan(slope). Slope-dependent noise model: RMS ~ a + b*tan_slope."),
    "aspect_sin": ("-", "CartoDEM", "sin(aspect), aspect = downslope direction clockwise from north."),
    "aspect_cos": ("-", "CartoDEM", "cos(aspect)."),
    "profile_curvature": ("1/m", "CartoDEM", "Zevenbergen-Thorne curvature along the slope direction."),
    "plan_curvature": ("1/m", "CartoDEM", "Zevenbergen-Thorne curvature across the slope direction."),
    "tri": ("m", "CartoDEM", "Riley terrain ruggedness index (3x3)."),
    "tpi_5": ("m", "CartoDEM", "Topographic position: height minus mean of a 5x5 window."),
    "tpi_15": ("m", "CartoDEM", "Topographic position, 15x15 window."),
    "relief": ("m", "CartoDEM", "Local relief (max-min) in a window."),
    "cop_z": ("m", "Copernicus DEM GLO-30", "Independent second DEM (a surface model, includes canopy)."),
    "cop_minus_carto": ("m", "derived", "cop_z - raw_z: disagreement between the two DEMs, a free signal about local error."),
    "ndvi": ("-", "Sentinel-2", "Normalised difference vegetation index, dry-season median composite."),
    "canopy_h": ("m", "user-supplied raster", "Canopy height (GEDI/Landsat or ETH). Canopy bias model: error = -f * canopy_h, 0<=f<=1."),
    "h_canopy": ("m", "ICESat-2 ATL08", "ATL08's own canopy height of the segment (98th percentile relative height)."),
    "h_te_uncertainty": ("m", "ICESat-2 ATL08", "Uncertainty of the terrain height. Used to weight least squares and to screen points."),
    "atl08_terrain_slope": ("m/m", "ICESat-2 ATL08", "ATL08's own along-track terrain slope."),
    "n_te_photons": ("count", "ICESat-2 ATL08", "Terrain photons in the segment."),
    "beam_strength": ("-", "ICESat-2 ATL08", "strong (spots 1,3,5) or weak."),
    "s2_nobs": ("count", "Sentinel-2", "Cloud-free observations behind each composite pixel."),
    "region": ("-", "derived", "western_ghats or eastern_ghats (nearest crest line decides in the overlap)."),
    "tile_id": ("-", "derived", "1-degree tile, named by its south-west corner, e.g. N11E076."),
}
PREFIXES = {"wc_": ("fraction/class", "ESA WorldCover 2021", "Share of each land-cover class in the 30 m cell (10 m source), or the modal class (wc_class)."),
            "B": ("reflectance", "Sentinel-2 L2A", "Surface reflectance band, dry-season median composite.")}


def describe(col: str) -> tuple[str, str, str]:
    if col in DESCRIPTIONS:
        return DESCRIPTIONS[col]
    for p, v in PREFIXES.items():
        if col.startswith(p):
            return v
    return ("", "", "")
