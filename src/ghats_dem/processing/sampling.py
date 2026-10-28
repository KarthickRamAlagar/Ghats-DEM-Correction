"""Read raster values at point locations without loading the whole raster (block by block)."""
from __future__ import annotations

import numpy as np
import rasterio
from rasterio.windows import Window


def sample_rows_cols(path, rows: np.ndarray, cols: np.ndarray, block_rows: int = 256) -> tuple[np.ndarray, list[str]]:
    """Values of EVERY band at (row, col) pixel positions. Returns (n_points x n_bands float32, band names).

    Points are grouped by horizontal block so memory stays at ~block_rows x width x bands.
    """
    rows = np.asarray(rows, dtype=int)
    cols = np.asarray(cols, dtype=int)
    with rasterio.open(path) as src:
        names = [src.descriptions[i] or f"band{i + 1}" for i in range(src.count)]
        out = np.full((rows.size, src.count), np.nan, dtype=np.float32)
        ok = (rows >= 0) & (rows < src.height) & (cols >= 0) & (cols < src.width)
        order = np.argsort(rows)
        i = 0
        n = rows.size
        while i < n:
            r = rows[order[i]]
            if not ok[order[i]]:
                i += 1
                continue
            r0 = (r // block_rows) * block_rows
            r1 = min(r0 + block_rows, src.height)
            j = i
            while j < n and rows[order[j]] < r1:
                j += 1
            sel = order[i:j]
            sel = sel[ok[sel]]
            if sel.size:
                block = src.read(window=Window(0, r0, src.width, r1 - r0)).astype(np.float32)
                out[sel] = block[:, rows[sel] - r0, cols[sel]].T
            i = j
    return out, names
