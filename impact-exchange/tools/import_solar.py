#!/usr/bin/env python3
"""Send solar detector output (solar/detect.py) to the exchange's solar check.

    python3 tools/import_solar.py solar/samples/SB.GRID.json
    python3 tools/import_solar.py results/*.json --url http://127.0.0.1:8000 --as 1

Each file names its project ("symbol"). The exchange compares the arrays added at the
site with the capacity the NGO reports, marks the project satellite-measured and fills
waiting bids that now accept it. Same as uploading the file under Committee -> Solar check.
"""
import argparse
import json
import sys

from import_impact import call


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", help="JSON files from solar/detect.py")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--as", dest="user", type=int, default=1, help="committee user id (default 1)")
    args = parser.parse_args()

    sites = {s["symbol"]: s["id"] for s in call(args.url, "/api/solar/sites", args.user)}
    checked = 0
    for path in args.files:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        symbol = data.get("symbol")
        if symbol not in sites:
            print(f"skip {path}: {symbol or 'no symbol'} is not a solar site on the exchange", file=sys.stderr)
            continue
        print(call(args.url, f"/api/admin/projects/{sites[symbol]}/solar", args.user, data)["message"])
        checked += 1
    print(f"{checked} site(s) checked.")


if __name__ == "__main__":
    main()
