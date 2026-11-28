"""NGO activities in Africa, step 1: pull the raw records out of the IATI bulk archive.

Source: the IATI Bulk Data Service, https://bulk-data.iatistandard.org/iati-data.zip
(official, no key; every dataset registered with IATI as the publishers' own XML,
about 0.8 GB zipped and 13 GB unzipped; verified 2026-11-28). The IATI Datastore
API would give the same activities but needs a subscription key.

An activity is kept when
  - a recipient country is in Africa (on the activity, or else on its transactions), and
  - the reporting organisation is an NGO (type 21, 22, 23 or 24), or an
    implementing organisation (role 4) is one.

Output: one JSON line per activity in data/cache/ngo/iati_activities.jsonl, with
everything the cleaning step (ngo_dataset.py) needs. Nothing is cleaned here.

Run with: uv run python -m waterpoint.pipeline.ngo_extract
"""

import json
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from xml.etree import ElementTree

from waterpoint import config, countries

CACHE = config.DATA_DIR / "cache" / "ngo"
ARCHIVE = CACHE / "iati-data.zip"
OUT = CACHE / "iati_activities.jsonl"

AFRICA_ISO2 = set(countries.ISO2.values())
NGO_TYPES = {"21", "22", "23", "24"}  # International, National, Regional, Partner-country-based NGO
IMPLEMENTING = {"4", "Implementing"}  # role code in IATI 2.x, word in 1.x
# activity-date type -> our name; IATI 2.x uses codes, 1.x words
DATE_TYPES = {
    "1": "start_planned", "2": "start_actual", "3": "end_planned", "4": "end_actual",
    "start-planned": "start_planned", "start-actual": "start_actual",
    "end-planned": "end_planned", "end-actual": "end_actual",
}  # fmt: skip
COMMITMENT = {"2", "C"}  # transaction type: code in 2.x, letter in 1.x


def _text(el) -> str:
    """The text of a title, name or organisation: its first narrative in 2.x, its own text in 1.x."""
    if el is None:
        return ""
    narrative = el.find("narrative")
    return ((narrative.text if narrative is not None else el.text) or "").strip()


def _code(el, child: str) -> str | None:
    found = el.find(child)
    return found.get("code") if found is not None else None


def _money(activity, element: str, default_currency: str | None) -> list:
    """[type, currency, value date, amount] for every budget or transaction value."""
    out = []
    for item in activity.iter(element):
        value = item.find("value")
        if value is None or not (value.text or "").strip():
            continue
        try:
            amount = float(value.text.replace(",", ""))
        except ValueError:
            continue
        kind = item.get("type") if element == "budget" else _code(item, "transaction-type")
        out.append([kind or "1", value.get("currency") or default_currency, value.get("value-date"), amount])
    return out


def _location(loc) -> dict:
    lat = lon = None
    pos = loc.find("point/pos")
    if pos is not None and pos.text:
        parts = pos.text.split()
        if len(parts) == 2:
            lat, lon = parts
    else:  # IATI 1.x
        coordinates = loc.find("coordinates")
        if coordinates is not None:
            lat, lon = coordinates.get("latitude"), coordinates.get("longitude")
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        lat = lon = None
    return {
        "name": _text(loc.find("name")),
        "lat": lat,
        "lon": lon,
        "exactness": _code(loc, "exactness"),
        "class": _code(loc, "location-class"),
        "reach": _code(loc, "location-reach"),
        "feature": _code(loc, "feature-designation") or _code(loc, "location-type"),
        "admin": [
            [a.get("vocabulary"), a.get("level"), a.get("code")] for a in loc.findall("administrative")
        ],
    }


def parse_activity(activity, dataset: str) -> dict | None:
    """The fields we need from one <iati-activity>, or None if it is not an NGO activity in Africa."""
    recipients = [
        [c.get("code", "").upper(), c.get("percentage")] for c in activity.findall("recipient-country")
    ]
    country_on_activity = bool(recipients)
    if not recipients:  # some publishers name the country only on the transactions
        codes = {c.get("code", "").upper() for c in activity.iterfind("transaction/recipient-country")}
        recipients = [[c, None] for c in sorted(codes)]
    if not any(code in AFRICA_ISO2 for code, _ in recipients):
        return None

    reporting = activity.find("reporting-org")
    reporting_type = reporting.get("type") if reporting is not None else None
    orgs = [
        {"ref": o.get("ref"), "type": o.get("type"), "role": o.get("role"), "name": _text(o),
         "activity_id": o.get("activity-id")}
        for o in activity.findall("participating-org")
    ]  # fmt: skip
    ngo_implements = any(o["role"] in IMPLEMENTING and o["type"] in NGO_TYPES for o in orgs)
    if reporting_type not in NGO_TYPES and not ngo_implements:
        return None

    dates = {}
    for d in activity.findall("activity-date"):
        name = DATE_TYPES.get(d.get("type", ""))
        if name and d.get("iso-date"):
            dates[name] = d.get("iso-date")
    currency = activity.get("default-currency")
    aid_types = {a.get("code") for a in activity.iter("default-aid-type")}
    aid_types |= {a.get("code") for a in activity.iterfind("transaction/aid-type")}
    return {
        "id": (activity.findtext("iati-identifier") or "").strip(),
        "dataset": dataset,
        "title": _text(activity.find("title")),
        "hierarchy": activity.get("hierarchy"),
        "updated": activity.get("last-updated-datetime"),
        "reporting": {
            "ref": reporting.get("ref") if reporting is not None else None,
            "type": reporting_type,
            "name": _text(reporting),
        },
        "orgs": orgs,
        "recipients": recipients,
        "country_on_activity": country_on_activity,
        "sectors": [[s.get("vocabulary") or "1", s.get("code"), s.get("percentage")] for s in activity.findall("sector")],
        "dates": dates,
        "status": _code(activity, "activity-status"),
        "aid_types": sorted(a for a in aid_types if a),
        "budgets": _money(activity, "budget", currency),
        "commitments": [m for m in _money(activity, "transaction", currency) if m[0] in COMMITMENT],
        "locations": [_location(loc) for loc in activity.findall("location")],
        "related": [[r.get("type"), r.get("ref")] for r in activity.findall("related-activity")],
        "provider_activities": sorted(
            {p.get("provider-activity-id") for p in activity.iterfind("transaction/provider-org")} - {None}
        ),
    }  # fmt: skip


def parse_file(name: str) -> tuple[list[str], dict]:
    """All kept activities of one XML file in the archive as JSON lines, plus counts."""
    counts = defaultdict(int)
    lines = []
    with zipfile.ZipFile(ARCHIVE) as archive, archive.open(name) as f:
        try:
            for _event, el in ElementTree.iterparse(f, events=("end",)):
                if el.tag != "iati-activity":
                    continue
                counts["activities"] += 1
                record = parse_activity(el, name.split("/")[-1])
                if record and record["id"]:
                    lines.append(json.dumps(record, ensure_ascii=False))
                    counts["kept"] += 1
                el.clear()
        except ElementTree.ParseError:
            counts["broken_files"] += 1  # what was read before the error is kept
    return lines, dict(counts)


def extract(workers: int = 8, echo=print) -> None:
    with zipfile.ZipFile(ARCHIVE) as archive:
        # largest first, so the workers stay evenly busy
        files = sorted(
            (i for i in archive.infolist() if i.filename.endswith(".xml")), key=lambda i: -i.file_size
        )
    names = [i.filename for i in files]
    echo(f"{len(names)} XML files, {sum(i.file_size for i in files) / 1e9:.1f} GB")
    totals = defaultdict(int)
    with OUT.open("w", encoding="utf-8") as out, ProcessPoolExecutor(workers) as pool:
        for done, (lines, counts) in enumerate(pool.map(parse_file, names, chunksize=4), start=1):
            out.writelines(line + "\n" for line in lines)
            for key, n in counts.items():
                totals[key] += n
            if done % 1000 == 0:
                echo(f"  {done}/{len(names)} files, {totals['kept']} activities kept")
    echo(f"activities read: {totals['activities']}, kept (NGO, Africa): {totals['kept']}, "
         f"files with broken XML: {totals['broken_files']}")  # fmt: skip
    echo(f"wrote {OUT}")


if __name__ == "__main__":
    extract(workers=int(sys.argv[1]) if len(sys.argv) > 1 else 8)
