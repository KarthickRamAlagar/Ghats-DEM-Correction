import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("etl01", ROOT / "etl" / "01_fetch_icesat2.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def test_search_is_done_once_then_reused(tmp_path, monkeypatch):
    m = _load()
    monkeypatch.setattr(m.config, "DATA_META", tmp_path)
    calls = []
    fake = [{"meta": {"native-id": f"ATL08_{i}.h5"}} for i in range(3)]
    monkeypatch.setattr(m.I2, "search_granules", lambda *a, **k: calls.append(a) or fake)
    args = (["N11E076", "N12E076"], "2018-10-01", "2026-10-01", "ATL08", None)
    assert m.search_cached(*args, refresh=False) == fake and len(calls) == 1
    assert m.search_cached(*args, refresh=False) == fake and len(calls) == 1          # second run: no new search
    m.search_cached(*args, refresh=True); assert len(calls) == 2                       # --refresh forces one
    m.search_cached(["N11E076"], *args[1:], refresh=False); assert len(calls) == 3     # different tiles: cache ignored
    m.search_cached(args[0], "2018-10-01", "2025-01-01", "ATL08", None, refresh=False); assert len(calls) == 4   # different dates: ignored


def test_damaged_cache_does_not_block(tmp_path, monkeypatch):
    m = _load()
    monkeypatch.setattr(m.config, "DATA_META", tmp_path)
    (tmp_path / "icesat2_granule_search.pkl").write_bytes(b"garbage")
    monkeypatch.setattr(m.I2, "search_granules", lambda *a, **k: [{"meta": {"native-id": "x"}}])
    assert m.search_cached(["N11E076"], "a", "b", "ATL08", None, refresh=False) == [{"meta": {"native-id": "x"}}]


def test_parallel_download_loop_processes_each_granule_once(tmp_path, monkeypatch):
    import sys, threading, time
    m = _load()
    for name in ("DATA_META", "ICESAT2_POINTS_DIR", "ICESAT2_RAW_TMP"):
        monkeypatch.setattr(m.config, name, tmp_path / name)
    monkeypatch.setattr(m.I2, "login", lambda: None)
    granules = [{"meta": {"native-id": f"ATL08_{i}.h5"}} for i in range(12)]
    monkeypatch.setattr(m, "search_cached", lambda *a, **k: granules)
    seen, running, peak, lock = [], [0], [0], threading.Lock()

    def fake(g, *a, **k):
        with lock:
            running[0] += 1; peak[0] = max(peak[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1; seen.append(g["meta"]["native-id"])
        return None if g["meta"]["native-id"] == "ATL08_3.h5" else 5

    monkeypatch.setattr(m.I2, "process_single_granule", fake)
    monkeypatch.setattr(sys, "argv", ["x", "--workers", "4"])
    m.main()
    assert sorted(seen) == sorted(g["meta"]["native-id"] for g in granules)      # every granule exactly once
    assert 1 < peak[0] <= 4                                                       # really parallel, never above --workers


def test_old_region_point_files_are_moved_aside_not_reused(tmp_path):
    from shapely.geometry import box
    m = _load()
    out = tmp_path / "points_by_granule"; out.mkdir()
    (out / "ATL08_old.parquet").write_bytes(b"x")                      # made for the old Ghats corridors, no marker
    poly = box(76.2, 8.0, 80.4, 13.6)
    m.guard_region(out, poly)
    assert not list(out.glob("*.parquet")) and (out / "_region.json").exists()
    aside = [p for p in tmp_path.iterdir() if "_OLD_REGION_" in p.name]
    assert len(aside) == 1 and (aside[0] / "ATL08_old.parquet").exists()          # kept, not deleted
    (out / "ATL08_new.parquet").write_bytes(b"y")
    m.guard_region(out, poly)                                          # same region again (a restart): files stay
    assert (out / "ATL08_new.parquet").exists() and len([p for p in tmp_path.iterdir() if "_OLD_REGION_" in p.name]) == 1
    m.guard_region(out, box(70, 5, 75, 9))                             # region changed again: moved aside again
    assert not list(out.glob("*.parquet"))
