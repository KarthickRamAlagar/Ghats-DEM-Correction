import io
import zipfile

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from ghats_dem.fetchers import bhoonidhi as B


def tif_bytes(w=8, s=10.0, n=11.0):
    mem = rasterio.io.MemoryFile()
    with mem.open(driver="GTiff", height=4, width=4, count=1, dtype="float32", crs="EPSG:4326", transform=from_origin(w, n, 0.25, 0.25)) as d:
        d.write(np.ones((1, 4, 4), dtype="float32"))
    return mem.read()


class Resp:
    def __init__(self, code=200, body=None, content=b"", text=""):
        self.status_code, self._body, self._content, self.text = code, body, content, text

    def json(self):
        return self._body

    def iter_content(self, chunk_size=1):
        yield self._content


class FakeSession:
    """Behaves like the documented API: login, STAC search with a next link, rate limits, downloads."""
    def __init__(self, download_script=None):
        self.calls, self.download_script = [], list(download_script or [])
        self.headers = {}

    def request(self, method, url, headers=None, json=None, params=None, stream=False, timeout=None):
        self.calls.append((method, url, params, json))
        if url.endswith("/auth/token"):
            if json.get("password") == "bad":
                return Resp(401, {}, text="UNAUTHORIZED")
            return Resp(200, {"access_token": "tok", "refresh_token": "ref", "expires_in": 1200})
        assert headers["Authorization"] == "Bearer tok"
        if url.endswith("/data/search"):
            page1 = {"features": [{"id": "A", "bbox": [77, 10, 78, 11]}], "links": [{"rel": "next", "href": "https://x/next2", "method": "GET"}]}
            return Resp(200, page1)
        if url.endswith("/next2"):
            return Resp(200, {"features": [{"id": "B", "bbox": [78, 10, 79, 11]}], "links": []})
        if url.endswith("/download"):
            code, content = self.download_script.pop(0) if self.download_script else (200, tif_bytes())
            return Resp(code, content=content, text="busy")
        raise AssertionError(url)


def client(session=None):
    sleeps = []
    c = B.BhoonidhiClient("me", "pw", session=session or FakeSession(), sleep=sleeps.append)
    c.sleeps = sleeps
    return c


def test_missing_credentials_give_a_clear_message():
    with pytest.raises(B.BhoonidhiError, match="BHOONIDHI_USER_ID"):
        B.BhoonidhiClient(None, None, session=FakeSession())


def test_bad_password_is_reported():
    with pytest.raises(B.BhoonidhiError, match="login failed"):
        B.BhoonidhiClient("me", "bad", session=FakeSession()).login()


def test_search_follows_next_links_and_sends_bbox():
    c = client(); c.login()
    items = list(c.search_bbox((77, 10, 78, 11)))
    assert [i["id"] for i in items] == ["A", "B"]
    method, url, params, _ = [x for x in c.session.calls if x[1].endswith("/data/search")][0]
    assert params["collections"] == B.COLLECTION and params["bbox"].startswith("77.000000,10.000000")


def test_download_waits_and_retries_on_429_and_412(tmp_path):
    s = FakeSession([(429, b""), (412, b""), (200, tif_bytes())])
    c = client(s); c.login()
    n = c.download("A", tmp_path / "A.download")
    assert n > 100 and (tmp_path / "A.download").exists() and not (tmp_path / "A.download.part").exists()
    assert len(c.sleeps) == 2 and c.sleeps[1] >= c.sleeps[0]          # waited, longer the second time


def test_download_gives_up_with_a_clear_error(tmp_path):
    s = FakeSession([(429, b"")] * 10)
    c = client(s); c.login()
    with pytest.raises(B.BhoonidhiError, match="kept failing"):
        c.download("A", tmp_path / "A.download", )


def test_token_is_refreshed_before_it_expires():
    t = [0.0]
    c = B.BhoonidhiClient("me", "pw", session=FakeSession(), sleep=lambda s: None, clock=lambda: t[0])
    c.login(); t[0] = 1200 - 30                                         # inside the 60 s safety margin
    list(c.search_bbox((77, 10, 78, 11)))
    grants = [x[3]["grant_type"] for x in c.session.calls if x[1].endswith("/auth/token")]
    assert grants == ["password", "refresh_token"] and c.logins == 1


def test_tile_boxes_and_filters():
    assert B.tile_boxes(["N10E077"]) == [(77.0, 10.0, 78.0, 11.0)]
    items = [{"id": "in", "bbox": [77.1, 10.1, 77.9, 10.9]}, {"id": "out", "bbox": [60, 10, 61, 11]}, {"id": "in", "bbox": [77.1, 10.1, 77.9, 10.9]}]
    keep = B.unique_by_id(B.filter_to_region(items, box(76, 8, 80, 13)))
    assert [i["id"] for i in keep] == ["in"]
    facts = B.describe_items([{"id": "x", "bbox": [77, 10, 77.125, 10.125], "properties": {"Online": "N", "a": 1}}])
    assert facts["width_deg"] == (0.125, 0.125) and facts["not_online"] == 1


def test_unpack_handles_zip_and_plain_geotiff_and_unknown(tmp_path):
    z = tmp_path / "a.download"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("CartoDEM_N10E077.tif", tif_bytes()); zf.writestr("readme.txt", "x")
    out = B.unpack(z, tmp_path / "tiles")
    assert [p.name for p in out] == ["CartoDEM_N10E077.tif"] and not z.exists()
    with rasterio.open(out[0]) as d:
        assert d.count == 1
    t = tmp_path / "b.download"; t.write_bytes(tif_bytes())
    assert B.unpack(t, tmp_path / "tiles")[0].suffix == ".tif"
    u = tmp_path / "c.download"; u.write_bytes(b"<html>nope</html>")
    assert B.unpack(u, tmp_path / "tiles") == [] and u.exists()          # kept so you can look at it
