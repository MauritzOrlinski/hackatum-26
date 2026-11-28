"""IATI parsing and row building (no network)."""

import pytest

from waterpoint.pipeline import iati

COLUMNS = [
    "iati-identifier", "title", "hierarchy", "activity-status-code",
    "reporting-org", "reporting-org-ref", "reporting-org-type-code",
    "recipient-country-code", "recipient-country-percentage",
    "sector-code", "sector-percentage", "sector-vocabulary-code",
    "start-planned", "start-actual", "end-planned", "end-actual",
    "total-Commitment-USD", "total-Disbursement-USD", "total-Expenditure-USD",
    *[f"participating-org{suffix} ({role})" for role in iati.ROLES for suffix in ("", "-ref", "-type-code")],
]  # fmt: skip


def row(**values) -> dict:
    base = dict.fromkeys(COLUMNS, "")
    base.update(
        {"iati-identifier": "XM-1", "title": "Wells and forests", "reporting-org": "Big Donor",
         "reporting-org-ref": "XM-DONOR", "reporting-org-type-code": "10", "hierarchy": "1"}
    )  # fmt: skip
    base.update({k.replace("__", " ").replace("_", "-"): v for k, v in values.items()})
    return base


def test_sector_mapping():
    assert [iati.sector_of(c) for c in ("14031", "140", "31220", "41030", "12262", "23230", "11220")] == [
        "water", "water", "forest", "forest", "malaria", "energy", "other",
    ]  # fmt: skip


def test_budget_is_split_by_country_and_sector():
    act = iati.parse_activity(
        row(
            recipient_country_code="UG;KE", recipient_country_percentage="25;75",
            sector_code="14031;31220;99", sector_percentage="60;40;100", sector_vocabulary_code="1;1;99",
            **{"total-Commitment-USD": "1000"},
        ),
        "UG",
    )  # fmt: skip
    assert act["budget"] == pytest.approx(250)  # 25 % of the activity is in Uganda
    assert act["sectors"] == pytest.approx({"water": 0.6, "forest": 0.4})  # vocabulary 99 is ignored
    assert iati.parse_activity(row(recipient_country_code="KE"), "UG") is None


def test_spending_stands_in_for_a_missing_commitment_and_country_may_be_missing():
    act = iati.parse_activity(row(**{"total-Disbursement-USD": "300", "total-Expenditure-USD": "50"}), "UG")
    assert act["budget"] == pytest.approx(350)
    assert act["country_on_activity"] is False
    assert act["sectors"] == {"other": 1.0}
    assert iati.parse_activity(row(recipient_country_code="UG"), "UG")["budget"] is None


def test_org_lists_are_only_paired_when_lengths_match():
    aligned = iati.parse_activity(
        row(recipient_country_code="UG", **{
            "participating-org (Implementing)": "Water NGO;Tree NGO",
            "participating-org-ref (Implementing)": "UG-NGO-1;UG-NGO-2",
            "participating-org-type-code (Implementing)": "22;21",
        }),
        "UG",
    )  # fmt: skip
    assert [o for o in aligned["orgs"] if o[3] == "implementing"] == [
        ("UG-NGO-1", "Water NGO", "22", "implementing"),
        ("UG-NGO-2", "Tree NGO", "21", "implementing"),
    ]
    ragged = iati.parse_activity(
        row(recipient_country_code="UG", **{
            "participating-org (Implementing)": "Water NGO;Tree NGO",
            "participating-org-ref (Implementing)": "UG-NGO-2",  # which one it belongs to is unknown
        }),
        "UG",
    )  # fmt: skip
    assert [o[0] for o in ragged["orgs"] if o[3] == "implementing"] == ["name:water ngo", "name:tree ngo"]


def test_rows_per_sector_and_location_with_budget_shared_out():
    act = iati.parse_activity(
        row(recipient_country_code="UG", sector_code="14031;31220", sector_percentage="50;50",
            sector_vocabulary_code="1;1", start_actual="2020-03-01", **{
                "total-Commitment-USD": "1000",
                "participating-org (Implementing)": "Water NGO",
                "participating-org-ref (Implementing)": "UG-NGO-1",
                "participating-org-type-code (Implementing)": "22",
            }),
        "UG",
    )  # fmt: skip
    locations = {
        "XM-1": [
            {"name": "Lira", "lat": 2.25, "lon": 32.9, "precision": 1},
            {"name": "Uganda", "lat": 1.37, "lon": 32.29, "precision": 2},
        ]
    }
    interventions, organisations, links = iati.build_rows([act], locations, "UG", "UGA")

    assert len(interventions) == 4  # 2 sectors x 2 locations
    assert {i["budget_usd"] for i in interventions} == {250.0}
    assert {i["organisation_id"] for i in interventions} == {"UG-NGO-1"}  # the implementer leads
    assert sorted({(i["location_name"], i["location_precision"]) for i in interventions}) == [
        ("Lira", "point"),
        ("Uganda", "country"),  # a "location" that is just the country
    ]
    assert ("UG-NGO-1", "Water NGO", "ngo", "22", "iati") in organisations
    assert ("iati", "XM-1", "XM-DONOR", "reporting") in links


def test_activity_without_location_is_one_country_level_row():
    act = iati.parse_activity(row(recipient_country_code="UG", sector_code="12262"), "UG")
    interventions, _, _ = iati.build_rows([act], {}, "UG", "UGA")
    assert [(i["sector"], i["location_precision"], i["lat"]) for i in interventions] == [
        ("malaria", "country", None)
    ]


def test_a_data_republisher_never_stands_in_as_the_organisation():
    act = iati.parse_activity(
        row(
            recipient_country_code="UG",
            **{"reporting-org": "AidData", "reporting-org-ref": "US-501c3-522318905"},
        ),
        "UG",
    )
    interventions, _, links = iati.build_rows([act], {}, "UG", "UGA")
    assert interventions[0]["organisation_id"] is None
    assert ("iati", "XM-1", "US-501c3-522318905", "reporting") in links  # still recorded as the publisher
