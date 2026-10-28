"""SMOKE TEST 1 - NASA Earthdata login + ATL08 search (about 20 seconds). Proves: .env credentials work, ATL08 is reachable."""
from ghats_dem.fetchers import icesat2 as I2


def main() -> None:
    I2.login()
    print("Earthdata login OK")
    import earthaccess
    res = earthaccess.search_data(short_name="ATL08", bounding_box=(76.5, 11.0, 77.5, 12.0), temporal=("2023-01-01", "2023-03-31"), count=-1)
    print(f"ATL08 granules over the Nilgiris, Jan-Mar 2023: {len(res)}")
    if not res:
        raise SystemExit("FAIL: no granules found")
    print("first granule:", res[0]["meta"]["native-id"])
    print("PASS")


if __name__ == "__main__":
    main()
