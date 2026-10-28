"""SMOKE TEST 4 (optional) - Copernicus Data Space token for Sentinel-1. Only needed if sentinel1.enabled: true."""
import requests

from ghats_dem import config
from ghats_dem.fetchers import sentinel1 as S1


def main() -> None:
    if not (config.CDSE_CLIENT_ID and config.CDSE_CLIENT_SECRET):
        raise SystemExit("CDSE_CLIENT_ID / CDSE_CLIENT_SECRET not set in .env (only needed for Sentinel-1)")
    r = requests.post(S1.CDSE_TOKEN_URL, data={"grant_type": "client_credentials", "client_id": config.CDSE_CLIENT_ID,
                                                "client_secret": config.CDSE_CLIENT_SECRET}, timeout=30)
    print("token request status:", r.status_code)
    print("PASS" if r.ok and "access_token" in r.json() else f"FAIL: {r.text[:200]}")


if __name__ == "__main__":
    main()
