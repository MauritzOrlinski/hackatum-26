"""NGO activity dataset: the cleaning rules on hand-made records."""

from xml.etree import ElementTree

import pandas as pd
import pytest

from waterpoint.pipeline import ngo_dataset as ngo
from waterpoint.pipeline import ngo_extract

ACTIVITY_XML = """
<iati-activity default-currency="EUR" hierarchy="2" last-updated-datetime="2025-01-01T00:00:00">
  <iati-identifier>NL-KVK-1-A</iati-identifier>
  <reporting-org ref="XM-DAC-7" type="10"><narrative>A ministry</narrative></reporting-org>
  <title><narrative>Wells for Soroti</narrative></title>
  <participating-org ref="NL-KVK-1" role="4" type="21"><narrative>Well NGO</narrative></participating-org>
  <activity-date type="2" iso-date="2019-03-01"/>
  <recipient-country code="ug" percentage="100"/>
  <location>
    <location-reach code="1"/>
    <point srsName="http://www.opengis.net/def/crs/EPSG/0/4326"><pos>1.71 33.61</pos></point>
    <exactness code="1"/><location-class code="2"/><feature-designation code="PPL"/>
    <administrative vocabulary="G1" level="2" code="226110"/>
  </location>
  <sector vocabulary="1" code="14030" percentage="100"/>
  <budget type="1"><value currency="EUR" value-date="2019-01-01">1000</value></budget>
  <transaction><transaction-type code="2"/><value value-date="2019-02-01">500</value></transaction>
  <related-activity ref="XM-DAC-7-PARENT" type="1"/>
</iati-activity>"""


def test_extract_keeps_an_activity_with_an_ngo_implementer_in_africa():
    a = ngo_extract.parse_activity(ElementTree.fromstring(ACTIVITY_XML), "file.xml")
    assert a["id"] == "NL-KVK-1-A" and a["recipients"] == [["UG", "100"]]
    assert a["dates"] == {"start_actual": "2019-03-01"}
    assert a["budgets"] == [["1", "EUR", "2019-01-01", 1000.0]]
    assert a["commitments"] == [["2", "EUR", "2019-02-01", 500.0]]  # the default currency
    loc = a["locations"][0]
    assert (loc["lat"], loc["lon"], loc["exactness"], loc["feature"]) == (1.71, 33.61, "1", "PPL")
    assert loc["admin"] == [["G1", "2", "226110"]]
    assert a["related"] == [["1", "XM-DAC-7-PARENT"]]


def test_extract_drops_activities_outside_africa_or_without_an_ngo():
    outside = ACTIVITY_XML.replace('code="ug"', 'code="NP"')
    assert ngo_extract.parse_activity(ElementTree.fromstring(outside), "f") is None
    no_ngo = ACTIVITY_XML.replace('role="4" type="21"', 'role="4" type="10"')
    assert ngo_extract.parse_activity(ElementTree.fromstring(no_ngo), "f") is None


def test_non_physical_work_is_recognised_by_aid_type_or_sector():
    assert ngo.is_non_physical(["A01"], [["1", "14030", "100"]])
    assert not ngo.is_non_physical(["A01", "C01"], [["1", "14030", "100"]])
    assert ngo.is_non_physical([], [["1", "15150", "60"], ["1", "14030", "40"]])
    assert not ngo.is_non_physical([], [["1", "15150", "40"], ["1", "14030", "60"]])
    assert ngo.is_non_physical([], [["1", "91010", None]])
    assert not ngo.is_non_physical([], [])


def test_approximate_locations_stay_only_when_tied_to_adm2_or_finer():
    exact = {"exactness": "1", "feature": None, "class": "2", "admin": []}
    assert ngo.keeps_exactness(exact) and ngo.location_precision(exact) == "point"
    approximate = exact | {"exactness": "2"}
    assert not ngo.keeps_exactness(approximate)
    assert ngo.keeps_exactness(approximate | {"feature": "ADM2"})
    assert ngo.keeps_exactness(approximate | {"admin": [["G1", "2", "x"]]})
    assert not ngo.keeps_exactness(approximate | {"feature": "ADM1"})
    # a division of unstated level is read as ADM1 unless a level 2 code says otherwise
    assert ngo.location_precision({"feature": "ADMD", "admin": []}) == "ADM1"
    assert ngo.location_precision({"feature": "ADMD", "admin": [["G1", "2", "x"]]}) == "ADM2"


def test_placeholders_are_country_or_capital_designations_and_points_near_them():
    points = {"UG": [(0.3136, 32.5811)]}  # Kampala
    row = {"lat": 1.71, "lon": 33.61, "country_iso2": "UG", "_feature": "PPL"}
    assert not ngo.is_placeholder(row, points, set())
    assert ngo.is_placeholder(row | {"_feature": "PCLI"}, points, set())
    assert ngo.is_placeholder(row | {"_feature": "PPLC"}, points, set())
    assert ngo.is_placeholder(row | {"lat": 0.3170, "lon": 32.5850}, points, set())  # 0.6 km away
    assert not ngo.is_placeholder(row | {"lat": 0.36, "lon": 32.58}, points, set())  # 5 km away
    assert ngo.is_placeholder(row, points, {(1.71, 33.61)})  # labelled as country elsewhere


def test_budget_prefers_revised_budgets_and_converts_by_month(tmp_path):
    rates_file = tmp_path / "rates.csv"
    rates_file.write_text(
        "Date,Rate,Currency,Frequency,Source\n2019-01-01,0.8,EUR,M,x\n2021-10-01,0.5,EUR,M,x\n"
    )
    rates = ngo.Rates(rates_file)
    record = {
        "budgets": [["1", "EUR", "2019-01-15", 800.0], ["2", "EUR", "2019-01-20", 400.0]],
        "commitments": [],
    }
    assert ngo.budget_usd(record, rates) == (pytest.approx(500.0), "budget")
    late = {"budgets": [], "commitments": [["2", "EUR", "2025-06-01", 100.0]]}  # after the file ends
    assert ngo.budget_usd(late, rates) == (pytest.approx(200.0), "commitments")
    unknown = {"budgets": [["1", "XYZ", "2019-01-01", 5.0]], "commitments": []}
    assert ngo.budget_usd(unknown, rates) == (None, None)


def _row(activity_id, lat, lon, **extra):
    return {
        "activity_id": activity_id, "source": "iati", "country_iso2": "UG", "lat": lat, "lon": lon,
        "title": "Wells for Soroti district", "start_date": "2019-03-01", "_links": [],
        "_reporter_implements": False, "_hierarchy": 1, "_updated": "2024",
        "_budget_total": 900.0, "_recipients": {"UG": 100.0}, "_n_recipients": 1,
    } | extra  # fmt: skip


def test_duplicates_keep_the_implementers_record_per_location():
    frame = pd.DataFrame([
        _row("DONOR-1", 1.71, 33.61),
        _row("DONOR-1", 2.50, 32.90),
        _row("NGO-1", 1.712, 33.611, _reporter_implements=True),  # same place, same title and year
        _row("NGO-1", 1.712, 33.611, _reporter_implements=True),  # repeated inside the activity
        _row("OTHER", 1.71, 33.61, title="A different project entirely"),
    ])  # fmt: skip
    kept = ngo.drop_duplicates(frame)
    assert sorted(zip(kept["activity_id"], kept["lat"], strict=True)) == [
        ("DONOR-1", 2.50), ("NGO-1", 1.712), ("OTHER", 1.71),
    ]  # fmt: skip


def test_duplicates_follow_links_between_activities_with_different_titles():
    frame = pd.DataFrame([
        _row("DONOR-1", 1.71, 33.61, title="Grant 4711 to a partner organisation"),
        _row("NGO-1", 1.71, 33.61, _reporter_implements=True, _links=["DONOR-1"]),
    ])  # fmt: skip
    assert ngo.drop_duplicates(frame)["activity_id"].tolist() == ["NGO-1"]


def test_budget_is_divided_equally_over_an_activitys_locations():
    frame = pd.DataFrame(
        [_row("A", 1.0, 33.0), _row("A", 2.0, 33.0), _row("A", 3.0, 33.0), _row("B", 1.0, 33.0)]
    )
    out = ngo.split_budget(frame).set_index(["activity_id", "lat"])
    assert (
        out.loc[("A", 1.0), "budget_usd"] == 300.0 and out.loc[("A", 1.0), "budget_split_method"] == "equal"
    )
    assert out.loc[("B", 1.0), "budget_usd"] == 900.0 and out.loc[("B", 1.0), "budget_split_method"] == "none"


def test_map_rows_take_ngo_sources_only_and_count_hdx_snapshots_once():
    from waterpoint.pipeline import ngo_load

    base = {"org_ref": None, "org_type": "National NGO", "country_iso2": "UG", "start_date": "2024-01-01",
            "end_date": None, "budget_usd": None, "lat": 1.0, "lon": 33.0, "location_precision": "ADM2",
            "admin1_pcode": "UG1", "admin2_pcode": "UG101", "title": None}  # fmt: skip
    frame = pd.DataFrame([
        base | {"activity_id": "A", "source": "iati", "org_name": "Well NGO", "org_ref": "NL-KVK-1", "sector_code": "14030"},
        base | {"activity_id": "h1", "source": "hdx_3w", "org_name": "Aid Org", "sector_code": "WSH"},
        base | {"activity_id": "h2", "source": "hdx_3w", "org_name": "Aid Org", "sector_code": "WSH",
                "start_date": "2024-04-01"},
        base | {"activity_id": "h3", "source": "hdx_3w", "org_name": "Aid Org", "sector_code": "HEA"},
        base | {"activity_id": "W", "source": "aiddata:WorldBank", "org_name": "World Bank", "sector_code": "140"},
        base | {"activity_id": "N", "source": "hdx_3w", "org_name": "No Place", "sector_code": "WSH", "lat": None},
    ])  # fmt: skip
    rows = ngo_load.prepare(frame).set_index("activity_id")
    assert sorted(rows.index) == ["A", "h1", "h2", "h3"]  # no AidData, no row without coordinates
    assert rows.loc["A", ["sector", "organisation_id", "country", "map_key"]].tolist() == [
        "water", "NL-KVK-1", "UGA", "A",
    ]  # fmt: skip
    assert rows.loc["h1", "organisation_id"] == "name:aid org"
    assert rows.loc["h1", "map_key"] == rows.loc["h2", "map_key"]  # two snapshots, one activity
    assert rows.loc["h3", "sector"] == "other" and rows.loc["h3", "map_key"] != rows.loc["h1", "map_key"]
