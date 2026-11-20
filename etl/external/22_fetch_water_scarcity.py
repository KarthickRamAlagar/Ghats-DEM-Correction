"""EXTERNAL 22 - Chennai water scarcity: lake storage (OpenCity), groundwater depth (India Data Portal / CGWB), CGWB monthly bulletins and
yearbook PDFs, and the TN SMART daily reservoir bulletin PDFs.

    uv run python etl/external/22_fetch_water_scarcity.py --dry-run          # lists what it would fetch, downloads nothing
    uv run python etl/external/22_fetch_water_scarcity.py --part opencity    # opencity | groundwater | cgwb | tnsmart | all (default)

The URLs came from web searches and are NOT verified from the build machine. A part that finds nothing is reported and skipped; the others carry on.
PDFs are stored as they are (parsing them into tables is a later step). Existing files are skipped, so it can be stopped and re-run.
"""
import argparse
import calendar
import datetime as dt
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ghats_dem import config
from ghats_dem.external.common import download_file, http_json, log, write_source


def tnsmart_names(day: dt.date) -> list[str]:
    """The portal used two file-name patterns (2024 files: reservoir_2024-03-13.pdf, 2025 files: reservoir_26-04-2025.pdf); both are tried."""
    return [f"reservoir_{day:%d-%m-%Y}.pdf", f"reservoir_{day:%Y-%m-%d}.pdf"]


def cgwb_bulletin_name(year: int, month: int) -> str:
    return f"Tamil Nadu_WL Bulletin {calendar.month_name[month]} {year}.pdf"


def month_list(start: str, today: dt.date) -> list[tuple[int, int]]:
    y, m = (int(x) for x in start.split("-"))
    out = []
    while (y, m) <= (today.year, today.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def ckan_resources(base: str, dataset: str) -> list[dict]:
    j = http_json(f"{base}/api/3/action/package_show?id={urllib.parse.quote(dataset)}", tries=4)
    return j["result"]["resources"] if j.get("success") else []


def fetch_ckan(base: str, dataset: str, out: Path, dry: bool) -> int:
    try:
        res = ckan_resources(base, dataset)
    except Exception as e:  # noqa: BLE001
        log.warning(f"  {dataset}: catalogue not readable ({str(e)[:90]})")
        return 0
    n = 0
    for r in res:
        url, fmt = r.get("url") or "", (r.get("format") or "").lower()
        if not url or fmt not in {"csv", "xlsx", "xls", "json", "pdf", "zip"}:
            continue
        name = urllib.parse.unquote(url.rsplit("/", 1)[-1].split("?")[0]) or f"{r.get('id')}.{fmt}"
        if not name.lower().endswith("." + fmt):
            name = f"{name}.{fmt}"
        log.info(f"  {dataset}: {r.get('name', name)} ({fmt}) -> {name}")
        if not dry:
            res_ = download_file(url, out / name)
            log.info(f"    {res_}")
            n += res_ in ("ok", "skip")
    return n


def is_pdf(path: Path) -> bool:
    """A real PDF starts with %PDF and is not a tiny error page (some servers answer 200 with a 200-byte HTML page for every address)."""
    try:
        with open(path, "rb") as f:
            return f.read(5) == b"%PDF-" and path.stat().st_size > 5000
    except OSError:
        return False


def clean_fake_pdfs(folder: Path) -> int:
    n = 0
    for f in folder.rglob("*.pdf"):
        if not is_pdf(f):
            f.unlink()
            n += 1
    return n


def probe(jobs: list[tuple[list[str], Path]], workers: int) -> tuple[int, int]:
    """Each job = (candidate URLs, destination). The first URL that answers is kept. Returns (got, missing)."""
    def one(job):
        urls, dest = job
        for u in urls:
            if download_file(u, dest, tries=1, timeout=60) in ("ok", "skip"):
                if is_pdf(dest):
                    return True
                dest.unlink(missing_ok=True)           # an HTML page saved under a .pdf name: not a hit
        return False
    with ThreadPoolExecutor(workers) as ex:
        r = list(ex.map(one, jobs))
    return sum(r), len(r) - sum(r)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--part", choices=["opencity", "groundwater", "cgwb", "tnsmart", "all"], default="all")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = config.load_external_cfg()["water_scarcity"]
    out = config.external_dir("water_scarcity")
    today, want = dt.date.today(), (lambda p: a.part in ("all", p))
    summary = {}
    removed = clean_fake_pdfs(out)
    if removed:
        log.info(f"removed {removed} earlier 'PDF' files that were really web pages")

    if want("opencity"):
        log.info("OpenCity Chennai lake levels")
        summary["opencity"] = fetch_ckan(cfg["opencity_base"], cfg["opencity_dataset"], out / "opencity_lakes", a.dry_run)
    if want("groundwater"):
        log.info("India Data Portal / CGWB depth to water level")
        summary["groundwater_table"] = fetch_ckan(cfg["groundwater_ckan_base"], cfg["groundwater_dataset"], out / "cgwb_depth_to_water", a.dry_run)
    if want("cgwb"):
        months = month_list(cfg["cgwb_bulletin_start"], today)
        base = cfg["cgwb_bulletin_base"].rstrip("/")
        jobs = [([f"{base}/{urllib.parse.quote(cgwb_bulletin_name(y, m))}"], out / "cgwb_bulletins" / cgwb_bulletin_name(y, m).replace(" ", "_")) for y, m in months]
        jobs += [([u], out / "cgwb_yearbooks" / urllib.parse.unquote(u.rsplit("/", 1)[-1]).replace(" ", "_")) for u in cfg.get("cgwb_yearbooks", [])]
        log.info(f"CGWB bulletins and yearbooks: {len(jobs)} files to try")
        if not a.dry_run:
            got, miss = probe(jobs, int(cfg["workers"]))
            summary["cgwb_pdfs"] = got
            log.info(f"  got {got}, not on the server {miss} (missing months are normal)")
    if want("tnsmart"):
        start = dt.date.fromisoformat(cfg["tnsmart_start"])
        days = [start + dt.timedelta(d) for d in range((today - start).days + 1)]
        base = cfg["tnsmart_base"].rstrip("/")
        jobs = [([f"{base}/{n}" for n in tnsmart_names(d)], out / "tnsmart_daily" / f"reservoir_{d:%Y-%m-%d}.pdf") for d in days]
        log.info(f"TN SMART daily bulletins: {len(jobs)} days to try")
        if not a.dry_run:
            got, miss = probe(jobs, int(cfg["workers"]))
            summary["tnsmart_pdfs"] = got
            log.info(f"  got {got}, not on the server {miss} (gaps are normal)")
    log.info(f"summary: {summary}")
    if not a.dry_run:
        write_source(out, {"source": "Chennai water scarcity inputs", "parts": summary,
                           "note": "OpenCity lake levels are on the 1st of each month in mcft; PDFs are raw and need parsing; check each source's licence before publishing"})


if __name__ == "__main__":
    main()
