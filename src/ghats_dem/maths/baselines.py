"""Baselines every technique must beat: nothing, a constant, and interpolation of the training errors over space.

All of them predict the ERROR at a new point from the errors measured at training points (the same target the models predict):
  raw           0 (leave the DEM as it is)
  median_shift  the training median error everywhere
  idw           inverse-distance weighting of the k nearest training errors (power 2)
  nearest       error of the nearest training point
  linear        Delaunay triangles, linear (= bilinear on a triangulation)
  cubic         Clough-Tocher C1 cubic on the triangulation (bicubic counterpart)
  spline        thin-plate spline (RBF) on the k nearest points
  kriging       ordinary kriging of the errors with a fitted variogram
Outside the convex hull linear/cubic fall back to the nearest value.
"""
from __future__ import annotations

import numpy as np
from scipy.interpolate import CloughTocher2DInterpolator, LinearNDInterpolator, RBFInterpolator
from scipy.spatial import cKDTree

from ghats_dem.maths import kriging as K


def idw(xy, e, xy_new, k: int = 12, power: float = 2.0):
    tree = cKDTree(xy)
    d, i = tree.query(xy_new, k=min(k, len(xy)))
    d, i = d.reshape(len(xy_new), -1), i.reshape(len(xy_new), -1)
    w = 1.0 / np.maximum(d, 1e-6) ** power
    return (w * e[i]).sum(1) / w.sum(1)


def nearest(xy, e, xy_new):
    return e[cKDTree(xy).query(xy_new, k=1)[1]]


def _with_fallback(interp, xy, e, xy_new):
    p = interp(xy_new)
    bad = ~np.isfinite(p)
    if bad.any():
        p[bad] = nearest(xy, e, xy_new[bad])
    return p


def linear(xy, e, xy_new):
    return _with_fallback(LinearNDInterpolator(xy, e), xy, e, xy_new)


def cubic(xy, e, xy_new):
    return _with_fallback(CloughTocher2DInterpolator(xy, e), xy, e, xy_new)


def spline(xy, e, xy_new, neighbors: int = 64, smoothing: float = 1.0):
    return RBFInterpolator(xy, e, neighbors=min(neighbors, len(xy)), smoothing=smoothing, kernel="thin_plate_spline")(xy_new)


def kriging(xy, e, xy_new, max_lag_km: float = 60.0, k: int = 24):
    emp = K.empirical_variogram(xy, e - e.mean(), max_lag_km)
    vg = K.fit_variogram(emp)
    return K.ordinary_kriging(xy, e - e.mean(), xy_new, vg, k=k)[0] + e.mean(), vg


SPATIAL = ("idw", "nearest", "linear", "cubic", "spline", "kriging")


def predict_baseline(name: str, xy, e, xy_new, **kw):
    if name == "raw":
        return np.zeros(len(xy_new))
    if name == "median_shift":
        return np.full(len(xy_new), float(np.median(e)))
    if name == "kriging":
        return kriging(xy, e, xy_new, **kw)[0]
    return {"idw": idw, "nearest": nearest, "linear": linear, "cubic": cubic, "spline": spline}[name](xy, e, xy_new, **kw)
