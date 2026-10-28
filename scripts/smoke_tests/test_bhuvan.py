"""SMOKE TEST 5 - Bhuvan/Bhoonidhi: CartoDEM has NO download API, so this only checks that you set the login and that the site answers.

You download CartoDEM tiles by hand (README step 'CartoDEM'); the tile list comes from `etl/03_index_cartodem.py --checklist`.
"""
import requests

from ghats_dem import config


def main() -> None:
    print("BHUVAN_USERNAME set:", bool(config.BHUVAN_USERNAME), "| BHUVAN_PASSWORD set:", bool(config.BHUVAN_PASSWORD))
    for url in ("https://bhuvan-app3.nrsc.gov.in/data/download/index.php", "https://bhoonidhi.nrsc.gov.in"):
        try:
            r = requests.get(url, timeout=20)
            print(f"{url} -> HTTP {r.status_code}")
        except Exception as e:  # noqa: BLE001
            print(f"{url} -> not reachable from this network ({type(e).__name__})")
    print("Next: put the downloaded GeoTIFFs in data/raw/cartodem/tiles/ and run etl/03_index_cartodem.py")


if __name__ == "__main__":
    main()
