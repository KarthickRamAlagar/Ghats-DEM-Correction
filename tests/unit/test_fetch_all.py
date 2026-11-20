import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("fetch_all", ROOT / "scripts" / "fetch_all.py")
FA = importlib.util.module_from_spec(spec); spec.loader.exec_module(FA)


def names(streams):
    return {s["name"]: s for s in streams}


def test_fresh_machine_without_keys():
    s = names(FA.plan({"bhoonidhi": False, "cds": False}, {"worldcover_needed": 6, "chirps_needed": 19}))
    assert s["cartodem"]["why"] and "BHOONIDHI" in s["cartodem"]["why"]
    assert s["glofas"]["why"] and "CDSAPI_KEY" in s["glofas"]["why"]
    assert s["small"]["cmd"][-7:] == ["--only", "10", "19", "11", "13", "18", "15", "20"][-7:] or "10" in s["small"]["cmd"]
    assert s["icesat2"]["cmd"][-2:] == ["--workers", "6"] and s["gfm"]["cmd"][-2:] == ["--only", "16"]


def test_finished_datasets_are_not_started_again():
    counts = {"boundaries": 2, "apy": 1, "worldpop": 1, "worldcover": 6, "worldcover_needed": 6, "landslides": 1, "chirps": 19, "chirps_needed": 19, "health": 1}
    s = names(FA.plan({"bhoonidhi": True, "cds": True}, counts))
    assert s["small"]["cmd"] is None and s["small"]["why"] == "already complete"
    assert s["cartodem"]["why"] is None and s["glofas"]["why"] is None


def test_only_the_missing_small_items_are_listed():
    counts = {"boundaries": 2, "apy": 1, "worldpop": 0, "worldcover": 5, "worldcover_needed": 6, "landslides": 0, "chirps": 19, "chirps_needed": 19, "health": 1}
    cmd = names(FA.plan({}, counts))["small"]["cmd"]
    assert cmd[cmd.index("--only") + 1:] == ["11", "13", "18"]
