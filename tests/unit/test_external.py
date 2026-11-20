import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest
from shapely.geometry import box

from ghats_dem import config
from ghats_dem.external import common as C

ROOT = Path(__file__).resolve().parents[2]


def _load(script: str):
    spec = importlib.util.spec_from_file_location(script.replace(".py", "").replace("-", "_").replace("1", "x1", 0), ROOT / "etl" / "external" / script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_frange_covers_interval_exactly_without_gaps():
    parts = list(C.frange(0.0, 1.0, 0.25))
    assert parts == [(0.0, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 1.0)]
    assert list(C.frange(0.0, 0.6, 0.25))[-1] == (0.5, 0.6)
    assert list(C.frange(1.0, 1.0, 0.25)) == []


def test_pieces_touch_polygon_and_snap_to_grid():
    poly = box(76.1, 11.1, 76.6, 11.4)
    pieces = C.pieces_in_polygon(poly, 0.25)
    assert (76.0, 76.25, 11.0, 11.25) in pieces and all(p[0] % 0.25 == 0 and p[2] % 0.25 == 0 for p in pieces)
    assert all(poly.intersects(box(p[0], p[2], p[1], p[3])) for p in pieces)
    assert not any(p[0] >= 76.75 for p in pieces)
    diag = box(0, 0, 1, 1).union(box(2, 2, 3, 3))                      # an L-shaped/diagonal corridor must not return the empty corner pieces
    assert C.pieces_in_polygon(diag, 1.0) == [(0.0, 1.0, 0.0, 1.0), (2.0, 3.0, 2.0, 3.0)]     # edge/corner contact alone adds nothing


def test_worldcover_tile_names_are_3_degree_sw_corner():
    assert C.worldcover_tile_name(11.4, 76.7) == "N09E075"             # verified live: this tile exists and covers 9-12 N, 75-78 E
    assert C.worldcover_tile_name(8.15, 77.5) == "N06E075"
    assert C.worldcover_tile_name(21.7, 86.3) == "N21E084"
    assert C.worldcover_tile_name(-0.5, -0.5) == "S03W003"
    tiles = C.worldcover_tiles(box(75.5, 9.5, 77.5, 11.5))
    assert tiles == ["N09E075"]
    assert set(C.worldcover_tiles(box(77.5, 11.5, 78.5, 12.5))) == {"N09E075", "N09E078", "N12E075", "N12E078"}


def test_month_chunks_and_daily_dates():
    ch = list(C.month_chunks(dt.date(2019, 5, 15), dt.date(2019, 8, 10), [6, 7, 8]))
    assert ch == [(dt.date(2019, 6, 1), dt.date(2019, 6, 30)), (dt.date(2019, 7, 1), dt.date(2019, 7, 31)), (dt.date(2019, 8, 1), dt.date(2019, 8, 10))]
    d = C.daily_dates([2023], [6, 7], today=dt.date(2023, 7, 10))
    assert len(d) == 30 + 10 and d[0] == dt.date(2023, 6, 1) and d[-1] == dt.date(2023, 7, 10)
    assert len(C.daily_dates([2024], [2], today=dt.date(2030, 1, 1))) == 29            # leap year
    assert C.daily_dates([2099], [6], today=dt.date(2026, 1, 1)) == []                 # never asks for days that do not exist yet


def test_chirps_url_matches_the_verified_pattern():
    assert C.chirps_url(dt.date(2023, 7, 5)) == "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/sat/2023/chirps-v3.0.sat.2023.07.05.tif"


def test_region_box_is_tamil_nadu_plus_margin():
    w, s, e, n = C.region_box()
    # state bounds 76.18..80.40 x 8.03..13.62 (buffered 0.05) plus the 0.25 margin
    assert w == pytest.approx(75.93, abs=0.02) and e == pytest.approx(80.65, abs=0.02)
    assert s == pytest.approx(7.78, abs=0.02) and n == pytest.approx(13.87, abs=0.02)


def test_download_file_atomic_skip_and_failure(tmp_path):
    src = tmp_path / "src.bin"; src.write_bytes(b"abc" * 1000)
    dest = tmp_path / "out" / "x.bin"
    assert C.download_file(src.as_uri(), dest) == "ok" and dest.read_bytes() == src.read_bytes()
    assert not list(dest.parent.glob("*.part"))
    src.write_bytes(b"changed")
    assert C.download_file(src.as_uri(), dest) == "skip" and dest.read_bytes() != b"changed"      # existing file is never overwritten
    bad = C.download_file((tmp_path / "missing.bin").as_uri(), tmp_path / "out" / "y.bin", tries=1)
    assert bad.startswith("FAILED") and not (tmp_path / "out" / "y.bin").exists() and not list(dest.parent.glob("*.part"))


def test_write_source_records_date_and_sha256(tmp_path):
    f = tmp_path / "d.csv"; f.write_text("a,b\n1,2\n")
    p = C.write_source(tmp_path, {"source": "test", "licence": "x"}, [f])
    rec = json.loads(p.read_text())
    assert rec["source"] == "test" and rec["downloaded_on"] == dt.date.today().isoformat()
    assert rec["sha256"]["d.csv"] == C.sha256_of(f) and len(rec["sha256"]["d.csv"]) == 64


def test_osm_query_contains_every_wanted_tag():
    mod = _load("14_fetch_osm.py")
    q = mod.query(config.load_external_cfg()["osm"]["tags"], 11.0, 76.0, 11.5, 76.5)
    assert "(11.0,76.0,11.5,76.5)" in q and "waterway" in q and "hospital" in q and "highway" in q and q.rstrip().endswith("out geom tags;")


def test_glofas_requests_use_the_shape_that_worked_before_and_areas_are_nwse():
    mod = _load("17_fetch_glofas.py")
    r = mod.hist_request(2020, [6, 7], 2024)
    assert r["product_type"] == ["consolidated"] and r["timespan"] == ["time_mean"] and r["month"] == ["06", "07"] and len(r["day"]) == 31
    assert mod.hist_request(2025, [6], 2024)["product_type"] == ["intermediate"]
    n, w, s, e = mod.area()
    assert n > s and e > w
    f = mod.forecast_request(dt.date(2026, 10, 27), "control_forecast")
    assert f["leadtime_hour"][0] == "24" and f["leadtime_hour"][-1] == "720" and len(f["leadtime_hour"]) == 30


def test_inventory_check_reports_missing_and_ok(tmp_path, monkeypatch):
    mod = _load("21_check_external.py")
    monkeypatch.setattr(mod.config, "DATA_EXTERNAL", tmp_path)
    (tmp_path / "boundaries" / "geoboundaries").mkdir(parents=True)
    for n in ("a", "b"):
        (tmp_path / "boundaries" / "geoboundaries" / f"{n}.geojson").write_text("{}")
    mod.main()
    rep = json.loads((tmp_path / "MANIFEST.json").read_text())
    assert rep["boundaries/geoboundaries"]["status"] == "OK" and rep["population/worldpop"]["status"] == "MISSING"
    assert rep["canopy_height"]["how"].startswith("MANUAL")


def test_health_script_uses_an_existing_file_without_a_key(tmp_path, monkeypatch):
    mod = _load("20_fetch_health_nin.py")
    monkeypatch.setattr(mod.config, "DATA_EXTERNAL", tmp_path)
    monkeypatch.setattr(mod.config, "DATA_GOV_IN_KEY", None)
    d = tmp_path / "health_facilities"; d.mkdir()
    (d / "nin_health_facilities.csv").write_text("name,lat,lon\na,1,2\nb,3,4\n")
    mod.main()                                                    # no key, no network: must not fail or download
    assert json.loads((d / "SOURCE.json").read_text())["rows"] == 2
    (d / "nin_health_facilities.csv").unlink()
    with pytest.raises(SystemExit) as e:
        mod.main()
    assert "copy the plains project" in str(e.value)


def test_osm_fetch_uses_curl_and_reports_its_error(monkeypatch):
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("osm14", root / "etl" / "external" / "14_fetch_osm.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    calls = []

    class R:
        def __init__(self, code, out=b"", err=b""):
            self.returncode, self.stdout, self.stderr = code, out, err

    monkeypatch.setattr(m.shutil, "which", lambda n: "/usr/bin/curl")
    monkeypatch.setattr(m.subprocess, "run", lambda cmd, **k: calls.append((cmd, k)) or R(0, b'{"elements": []}'))
    assert m.fetch("https://x/api", b"data=1") == b'{"elements": []}'
    assert calls[0][0][0] == "curl" and calls[0][1]["input"] == b"data=1" and "--compressed" in calls[0][0]
    monkeypatch.setattr(m.subprocess, "run", lambda cmd, **k: R(35, b"", b"SSL connect error"))
    import pytest
    with pytest.raises(RuntimeError, match="curl exit 35"):
        m.fetch("https://x/api", b"data=1")
