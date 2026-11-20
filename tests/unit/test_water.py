import datetime as dt
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("w22", Path(__file__).parents[2] / "etl/external/22_fetch_water_scarcity.py")
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)


def test_tnsmart_names_both_patterns():
    assert w.tnsmart_names(dt.date(2025, 4, 26)) == ["reservoir_26-04-2025.pdf", "reservoir_2025-04-26.pdf"]


def test_cgwb_name_and_months():
    assert w.cgwb_bulletin_name(2025, 8) == "Tamil Nadu_WL Bulletin August 2025.pdf"
    assert w.month_list("2024-11", dt.date(2025, 2, 10)) == [(2024, 11), (2024, 12), (2025, 1), (2025, 2)]
