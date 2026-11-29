#!/usr/bin/env python3
"""Push impact measurements (e.g. from the satellite pipeline) into the exchange.

    python3 tools/import_impact.py tools/sample_measurements.csv
    python3 tools/import_impact.py results.csv --url http://127.0.0.1:8000 --as 1

CSV columns (header required):
    symbol          project symbol, e.g. GB.LAND
    score_per_unit  measured impact points per unit (optional: leave it out to only mark the evidence)
    impact_source   optional, defaults to "satellite"

Each row calls POST /api/admin/projects/{id}/impact as the charity committee.
The project's price of impact changes with the new score, and waiting
"best value" bids that now accept that price fill straight away.
"""
import argparse
import csv
import json
import sys
import urllib.error
import urllib.request


def call(base, path, user, body=None):
    request = urllib.request.Request(
        base.rstrip("/") + path,
        data=None if body is None else json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-User": str(user)},
        method="GET" if body is None else "POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("error", detail)
        except ValueError:
            pass
        raise SystemExit(f"{path}: HTTP {err.code}: {detail}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", help="measurements CSV")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--as", dest="user", type=int, default=1, help="committee user id (default 1)")
    args = parser.parse_args()

    overview = call(args.url, "/api/admin/overview", args.user)
    ids = {p["symbol"]: p["id"] for p in overview["listed"] + overview["pending"]}
    updated = 0
    with open(args.csv, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            symbol = (row.get("symbol") or "").strip()
            if symbol not in ids:
                print(f"skip {symbol or '(blank)'}: not on the exchange", file=sys.stderr)
                continue
            body = {k: row[k].strip() for k in ("score_per_unit",) if (row.get(k) or "").strip()}
            body["impact_source"] = (row.get("impact_source") or "").strip() or "satellite"
            result = call(args.url, f"/api/admin/projects/{ids[symbol]}/impact", args.user, body)
            print(result["message"])
            updated += 1
    print(f"{updated} project(s) updated.")


if __name__ == "__main__":
    main()
