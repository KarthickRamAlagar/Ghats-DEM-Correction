"""Pretends people are using the app, so latency, request and error charts have real numbers to draw.
Standard library only. Nothing is written to the database; every call is a normal read of the API.

    python scripts/mock_api_usage.py --once                  # one pass over every endpoint (about 20 requests)
    python scripts/mock_api_usage.py --minutes 10 --rate 4   # about 4 requests a second for 10 minutes
    python scripts/mock_api_usage.py --base http://127.0.0.1:8080/api    # go through NGINX instead
    python scripts/mock_api_usage.py --minutes 5 --bad 0.05  # also send 5% bad requests so the error chart moves
Stop any time with Ctrl+C. A summary prints at the end.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

# real places in Tamil Nadu (lat, lon): coast, delta, hills, plains
PLACES = [(13.0827, 80.2707), (13.1067, 80.2894), (11.0168, 76.9558), (9.9252, 78.1198), (10.7905, 78.7047), (8.7139, 77.7567),
          (11.6643, 78.1460), (12.9165, 79.1325), (10.9601, 79.3745), (11.4064, 76.6932), (10.3833, 79.3167), (9.2876, 79.3129),
          (11.7480, 79.7714), (8.0883, 77.5385), (10.0, 77.5)]

LATENCY: dict[str, list[float]] = {}
STATUS: dict[int, int] = {}
LOCK = threading.Lock()


def jitter(p):
    return round(p[0] + random.uniform(-0.04, 0.04), 5), round(p[1] + random.uniform(-0.04, 0.04), 5)


def calls(base: str):
    """(label, method, url, body) choices, weighted by how often a person would do each."""
    la, lo = jitter(random.choice(PLACES))
    rad = random.choice([3, 5, 10])
    rise = random.choice([1, 2, 3, 4])
    z = round(random.uniform(2, 120), 1)
    g = f"lat={la}&lon={lo}"
    return [
        (6, "health", "GET", f"{base}/health", None),
        (4, "model info", "GET", f"{base}/model/info", None),
        (4, "maths results", "GET", f"{base}/maths/results", None),
        (3, "model features", "GET", f"{base}/model/features", None),
        (3, "feature importance", "GET", f"{base}/model/contributions/global", None),
        (3, "technical defaults", "GET", f"{base}/predict/technical/defaults", None),
        (5, "sdg meta", "GET", f"{base}/sdg/meta", None),
        (5, "sdg summary", "GET", f"{base}/sdg/summary", None),
        (4, "sdg districts", "GET", f"{base}/sdg/districts", None),
        (3, "sdg yearly", "GET", f"{base}/sdg/yearly", None),
        (3, "sdg map", "GET", f"{base}/sdg/map", None),
        (5, "region lookup", "GET", f"{base}/region/nearest?{g}", None),
        (8, "sdg scenario", "GET", f"{base}/sdg/chain/scenario?{g}&radius_km={rad}&rise_m={rise}&mode={random.choice(['level', 'river'])}", None),
        (5, "sdg curve", "GET", f"{base}/sdg/chain/curve?{g}&radius_km={rad}", None),
        (5, "sdg point check", "GET", f"{base}/sdg/chain/point?{g}&raw_z={z}&corrected_z={z - random.uniform(0, 3):.1f}&rise_m={rise}", None),
        (4, "sdg 3D terrain", "GET", f"{base}/sdg/chain/scene?{g}&radius_km={min(rad, 3)}", None),
        (3, "sdg 3D scene", "GET", f"{base}/sdg/chain/scene3d?{g}&radius_km=2&rise_m={rise}&mode=level", None),
    ]


def one(base: str, bad: float, timeout: float):
    if random.random() < bad:                                    # a request that should fail: bad coordinates or unknown path
        label, url = random.choice([("bad place (outside TN)", f"{base}/sdg/chain/scenario?lat=51.5&lon=-0.12"),
                                    ("unknown path", f"{base}/no/such/route"),
                                    ("bad radius", f"{base}/sdg/chain/scenario?lat=13.08&lon=80.27&radius_km=999")])
        method, body = "GET", None
    else:
        table = calls(base)
        label, method, url, body = random.choices(table, weights=[t[0] for t in table])[0][1:]
    req = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json", "User-Agent": "dem-mock-usage/1"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read()
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception:  # noqa: BLE001
        code = 0
    ms = (time.perf_counter() - t0) * 1000
    with LOCK:
        LATENCY.setdefault(label, []).append(ms)
        STATUS[code] = STATUS.get(code, 0) + 1


def summary():
    print("\n{:<26}{:>7}{:>10}{:>10}{:>10}".format("endpoint", "calls", "p50 ms", "p95 ms", "max ms"))
    for k, v in sorted(LATENCY.items()):
        v = sorted(v)
        print("{:<26}{:>7}{:>10.0f}{:>10.0f}{:>10.0f}".format(k, len(v), statistics.median(v), v[min(len(v) - 1, int(0.95 * len(v)))], v[-1]))
    print("status codes:", json.dumps(dict(sorted(STATUS.items()))), "(0 = no answer, is the API running?)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8000/api", help="API base, default http://127.0.0.1:8000/api")
    ap.add_argument("--minutes", type=float, default=5)
    ap.add_argument("--rate", type=float, default=3, help="requests per second")
    ap.add_argument("--bad", type=float, default=0.03, help="share of deliberately bad requests (0 to 1)")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--once", action="store_true", help="one pass over every endpoint, then stop")
    a = ap.parse_args()
    base = a.base.rstrip("/")
    try:
        if a.once:
            for w, label, m, url, body in calls(base):
                one_url = urllib.request.Request(url, method=m)
                t0 = time.perf_counter()
                try:
                    with urllib.request.urlopen(one_url, timeout=a.timeout) as r:
                        r.read(); code = r.status
                except urllib.error.HTTPError as e:
                    code = e.code
                except Exception:  # noqa: BLE001
                    code = 0
                with LOCK:
                    LATENCY.setdefault(label, []).append((time.perf_counter() - t0) * 1000)
                    STATUS[code] = STATUS.get(code, 0) + 1
                print(f"{code}  {label}")
        else:
            end = time.time() + a.minutes * 60
            print(f"Sending about {a.rate:g} requests/second to {base} for {a.minutes:g} min. Ctrl+C to stop.")
            with ThreadPoolExecutor(max_workers=max(2, int(a.rate * 2))) as ex:
                n = 0
                while time.time() < end:
                    ex.submit(one, base, a.bad, a.timeout)
                    n += 1
                    time.sleep(random.expovariate(a.rate))     # random gaps look like real people, not a metronome
                    if n % 50 == 0:
                        print(f"  {n} sent", end="\r")
    except KeyboardInterrupt:
        print("\nStopped.")
    summary()


if __name__ == "__main__":
    main()
