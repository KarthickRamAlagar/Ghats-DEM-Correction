"""Sentinel-1 radar backscatter (VV, VH in dB) via Copernicus Data Space + Sentinel Hub. OPTIONAL (off by default).

Ported from the plains project's working fetcher (same credentials: CDSE_CLIENT_ID / CDSE_CLIENT_SECRET,
same server-side dB conversion, same retry-with-backoff). Two changes:
  * each 1-degree tile is requested as 0.5-degree sub-tiles (keeps every request under the pixel limit)
    and all sub-tiles are warped onto the shared tile grid (no seam gaps);
  * a time WINDOW is requested (most-recent mosaic inside it) instead of one single date, because a
    single date left 36-88% of the plains area empty.
Radar layover/shadow on steep slopes is worst exactly where the Ghats need help, so treat it as an
experiment: the plains project dropped radar (no gain in spatial validation).
"""
from __future__ import annotations

import numpy as np
import rasterio
from rasterio.transform import from_bounds
from rasterio.warp import Resampling
from sentinelhub import (BBox, CRS, DataCollection, MimeType, MosaickingOrder, SentinelHubRequest, SHConfig,
                         bbox_to_dimensions)

from ghats_dem import config
from ghats_dem.grid import TileGrid, first_valid, warp_to_grid
from ghats_dem.io_utils import get_logger, retry

log = get_logger("sentinel1")
CDSE_BASE_URL = "https://sh.dataspace.copernicus.eu"
CDSE_TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"

EVALSCRIPT = """
//VERSION=3
function setup() {
    return { input: ["VV", "VH"], output: { bands: 2, sampleType: "FLOAT32" } };
}
function evaluatePixel(sample) {
    // Sentinel Hub returns LINEAR power; convert to decibels here (the plains project's bug 1)
    return [10 * Math.log10(Math.max(sample.VV, 1e-10)), 10 * Math.log10(Math.max(sample.VH, 1e-10))];
}
"""


def get_sh_config() -> SHConfig:
    cfg = SHConfig()
    cfg.sh_client_id = config.CDSE_CLIENT_ID
    cfg.sh_client_secret = config.CDSE_CLIENT_SECRET
    cfg.sh_base_url = CDSE_BASE_URL
    cfg.sh_token_url = CDSE_TOKEN_URL
    if not cfg.sh_client_id or not cfg.sh_client_secret:
        raise RuntimeError("CDSE_CLIENT_ID / CDSE_CLIENT_SECRET are not set in .env")
    return cfg


def sub_tiles(core_bounds: tuple[float, float, float, float], step: float) -> list[tuple[float, float, float, float]]:
    w, s, e, n = core_bounds
    out, lon = [], w
    while lon < e - 1e-9:
        lat = s
        while lat < n - 1e-9:
            out.append((lon, lat, min(lon + step, e), min(lat + step, n)))
            lat += step
        lon += step
    return out


def download_vv_vh(sub_bbox, time_interval: tuple[str, str], resolution: int = 30) -> tuple[np.ndarray, tuple]:
    """(array rows x cols x 2 in dB, bounds) for one sub-tile."""
    cfg = get_sh_config()
    bbox = BBox(bbox=sub_bbox, crs=CRS.WGS84)
    size = bbox_to_dimensions(bbox, resolution=resolution)
    coll = DataCollection.SENTINEL1_IW.define_from("SENTINEL1_IW_CDSE", service_url=CDSE_BASE_URL)

    def call():
        req = SentinelHubRequest(
            evalscript=EVALSCRIPT,
            input_data=[SentinelHubRequest.input_data(data_collection=coll, time_interval=time_interval,
                                                      mosaicking_order=MosaickingOrder.MOST_RECENT)],
            responses=[SentinelHubRequest.output_response("default", MimeType.TIFF)],
            bbox=bbox, size=size, config=cfg)
        return req.get_data()[0]

    data = retry(call, attempts=4, wait_s=5, what=f"Sentinel-1 {sub_bbox}", logger=log)
    return data, tuple(sub_bbox)


def read_s1_tile(grid: TileGrid, time_interval: tuple[str, str], resolution: int = 30, step: float = 0.5) -> dict[str, np.ndarray]:
    layers = {"vv": [], "vh": []}
    for sb in sub_tiles(grid.core_bounds, step):
        data, (w, s, e, n) = download_vv_vh(sb, time_interval, resolution)
        h, wd = data.shape[0], data.shape[1]
        tr = from_bounds(w, s, e, n, wd, h)
        for k, name in enumerate(("vv", "vh")):
            arr = np.where(np.isfinite(data[:, :, k]) & (data[:, :, k] > -100), data[:, :, k], np.nan).astype(np.float32)
            layers[name].append(warp_to_grid(arr, grid, src_transform=tr, src_crs="EPSG:4326", resampling=Resampling.bilinear))
    return {k: first_valid(v) for k, v in layers.items()}
