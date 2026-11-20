"""CartoDEM from the Bhoonidhi (NRSC/ISRO) open-data API: search by tile, download, unzip. Replaces clicking through the portal.

API documented at https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/ . You need a Bhoonidhi login (free): https://bhoonidhi.nrsc.gov.in/bhoonidhi/login.html
Collection: CartoSat-1_PAN_CartoDEM_30m. Search follows the STAC standard; a download is GET /download?id=<id>&collection=<collection>.
Published limits (per IP): 20 logins/hour, 3 searches/second, 2 downloads/minute, 5 downloads at once (HTTP 412 above that), HTTP 429 when too fast.
Everything that needs the network goes through `BhoonidhiClient`, whose session can be replaced, so the logic is unit-tested without a login.
"""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Iterator

BASE = "https://bhoonidhi-api.nrsc.gov.in"
COLLECTION = "CartoSat-1_PAN_CartoDEM_30m"
DOWNLOAD_GAP_S = 31.0          # the published limit is 2 downloads per minute per IP


class BhoonidhiError(RuntimeError):
    pass


class BhoonidhiClient:
    def __init__(self, user: str | None, password: str | None, session=None, base: str = BASE, sleep=time.sleep, clock=time.time):
        if not user or not password:
            raise BhoonidhiError("BHOONIDHI_USER_ID and BHOONIDHI_PASSWORD are not set in .env. Register (free) at "
                                 "https://bhoonidhi.nrsc.gov.in/bhoonidhi/login.html and put both in .env")
        if session is None:
            import requests
            session = requests.Session()
            session.headers["User-Agent"] = "ghats-dem-math/1.0 (university research)"
        self.user, self.password, self.session, self.base, self.sleep, self.clock = user, password, session, base.rstrip("/"), sleep, clock
        self.access = self.refresh = None
        self.expires_at = 0.0
        self.logins = 0

    # ------------------------------------------------------------------ auth
    def login(self) -> None:
        r = self.session.request("POST", f"{self.base}/auth/token", json={"userId": self.user, "password": self.password, "grant_type": "password"}, timeout=60)
        if r.status_code != 200:
            raise BhoonidhiError(f"login failed (HTTP {r.status_code}): check BHOONIDHI_USER_ID / BHOONIDHI_PASSWORD. Answer: {self._brief(r)}")
        self._store(r.json())
        self.logins += 1

    def _store(self, tok: dict) -> None:
        self.access, self.refresh = tok["access_token"], tok.get("refresh_token")
        self.expires_at = self.clock() + float(tok.get("expires_in", 1200))

    def _ensure_token(self) -> None:
        if self.access and self.clock() < self.expires_at - 60:
            return
        if self.refresh:
            r = self.session.request("POST", f"{self.base}/auth/token", json={"userId": self.user, "refresh_token": self.refresh, "grant_type": "refresh_token"}, timeout=60)
            if r.status_code == 200:
                self._store(r.json())
                return
        self.login()

    @staticmethod
    def _brief(r) -> str:
        try:
            return str(r.text)[:200]
        except Exception:  # noqa: BLE001
            return ""

    # ------------------------------------------------------------------ requests with the documented limits handled
    def request(self, method: str, path_or_url: str, tries: int = 6, **kw):
        url = path_or_url if path_or_url.startswith("http") else f"{self.base}{path_or_url}"
        wait = 5.0
        timeout = kw.pop("timeout", 120)
        for attempt in range(1, tries + 1):
            self._ensure_token()
            r = self.session.request(method, url, headers={"Authorization": f"Bearer {self.access}"}, timeout=timeout, **kw)
            code = r.status_code
            if code == 401 and attempt < tries:                  # token no longer valid: log in again once
                self.access = None
                continue
            if code == 429 or code == 412 or code >= 500:         # too fast / too many downloads / server trouble: wait longer each time
                if attempt == tries:
                    break
                self.sleep(min(wait * (2 if code == 429 else 1), 120)); wait *= 2
                continue
            return r
        raise BhoonidhiError(f"{method} {url} kept failing (last HTTP {code}): {self._brief(r)}")

    # ------------------------------------------------------------------ catalogue
    def search_bbox(self, bbox, collection: str = COLLECTION, datetime: str | None = None, limit: int = 500) -> Iterator[dict]:
        """STAC items whose footprint touches bbox = (west, south, east, north); follows the 'next' links."""
        params = {"collections": collection, "bbox": ",".join(f"{x:.6f}" for x in bbox), "limit": limit}
        if datetime:
            params["datetime"] = datetime
        r = self.request("GET", "/data/search", params=params)
        seen_pages = 0
        while True:
            if r.status_code != 200:
                raise BhoonidhiError(f"search failed (HTTP {r.status_code}): {self._brief(r)}")
            body = r.json()
            yield from body.get("features", [])
            nxt = next((ln for ln in body.get("links", []) if ln.get("rel") == "next"), None)
            seen_pages += 1
            if not nxt or not body.get("features") or seen_pages > 200:
                return
            if str(nxt.get("method", "GET")).upper() == "POST":
                r = self.request("POST", nxt["href"], json=nxt.get("body", {}))
            else:
                r = self.request("GET", nxt["href"])
            self.sleep(0.4)                                       # 3 searches per second is the limit

    # ------------------------------------------------------------------ download
    def download(self, item_id: str, dest: Path, collection: str = COLLECTION) -> int:
        """Stream one product to `dest` (via a .part file). Returns the size in bytes."""
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        r = self.request("GET", "/download", params={"id": item_id, "collection": collection}, stream=True)
        if r.status_code != 200:
            raise BhoonidhiError(f"download of {item_id} failed (HTTP {r.status_code}): {self._brief(r)}")
        n = 0
        with open(part, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                if chunk:
                    f.write(chunk); n += len(chunk)
        if n == 0:
            part.unlink(missing_ok=True)
            raise BhoonidhiError(f"download of {item_id} was empty")
        part.replace(dest)
        return n


# ---------------------------------------------------------------------- pure helpers (no network)
def tile_boxes(tiles: list[str]) -> list[tuple[float, float, float, float]]:
    """'N10E077' -> (77, 10, 78, 11)."""
    out = []
    for t in tiles:
        lat, lon = int(t[1:3]), int(t[4:7])
        out.append((float(lon), float(lat), float(lon + 1), float(lat + 1)))
    return out


def item_bbox(item: dict):
    bb = item.get("bbox")
    if bb and len(bb) >= 4:
        return tuple(float(x) for x in bb[:4])
    g = item.get("geometry")
    if g:
        from shapely.geometry import shape
        return shape(g).bounds
    return None


def describe_items(items: list[dict]) -> dict:
    """Short facts printed before anything is downloaded, so you can see what the portal calls a 'tile'."""
    boxes = [b for b in (item_bbox(i) for i in items) if b]
    out = {"items": len(items), "with_footprint": len(boxes)}
    if boxes:
        w = [b[2] - b[0] for b in boxes]; h = [b[3] - b[1] for b in boxes]
        out.update(width_deg=(round(min(w), 4), round(max(w), 4)), height_deg=(round(min(h), 4), round(max(h), 4)))
    props = (items[0].get("properties") or {}) if items else {}
    out["example_id"] = items[0].get("id") if items else None
    out["example_properties"] = {k: props[k] for k in list(props)[:14]}
    out["not_online"] = sum(1 for i in items if str((i.get("properties") or {}).get("Online", "Y")).upper() == "N")
    return out


def filter_to_region(items: list[dict], polygon) -> list[dict]:
    """Keep items whose footprint overlaps the study polygon (the per-tile searches also return neighbours)."""
    from shapely.geometry import box
    keep = []
    for i in items:
        b = item_bbox(i)
        if b is None or polygon.intersects(box(*b)):
            keep.append(i)
    return keep


def unique_by_id(items: list[dict]) -> list[dict]:
    seen, out = set(), []
    for i in items:
        if i.get("id") not in seen:
            seen.add(i.get("id")); out.append(i)
    return out


def unpack(path: Path, tiles_dir: Path, keep_zip: bool = False) -> list[Path]:
    """A download is a GeoTIFF or a zip holding one. Put .tif files in tiles_dir; return their paths ([] if the format is something else)."""
    path, tiles_dir = Path(path), Path(tiles_dir)
    tiles_dir.mkdir(parents=True, exist_ok=True)
    with open(path, "rb") as f:
        head = f.read(4)
    out: list[Path] = []
    if head[:2] == b"PK":
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.lower().endswith((".tif", ".tiff")) and not name.endswith("/"):
                    target = tiles_dir / Path(name).name
                    with z.open(name) as src, open(target.with_name(target.name + ".part"), "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    target.with_name(target.name + ".part").replace(target)
                    out.append(target)
        if out and not keep_zip:
            path.unlink()
    elif head in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        target = tiles_dir / (path.stem if path.suffix.lower() in (".tif", ".tiff", ".part") else path.name)
        target = target if target.suffix.lower() in (".tif", ".tiff") else target.with_suffix(".tif")
        path.replace(target)
        out.append(target)
    return out
