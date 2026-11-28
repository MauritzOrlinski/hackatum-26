"""Parsers of the sector sources (no network)."""

from datetime import date

from waterpoint.pipeline import energy, forest


def test_forest_start_dates():
    assert forest.parse_start("09/19/2013") == date(2013, 9, 19)
    assert forest.parse_start("") is None
    assert forest.parse_start("19/09/2013") is None  # a day-first date is not guessed at


def test_energy_site_fields_and_units():
    fields = energy.FILES["TZA"][2]
    site = energy.parse_site(
        {"Name": "Chipole Mission", "Type_": "Hydro", "Year_": "2016", "Capacity_k": "5000",
         "Operators": "Chipole RC Mission", "Ownership": "FBO", "Project_Fu": "0", "District": "Songea Rural"},
        fields,
    )  # fmt: skip
    assert site == {
        "name": "Chipole Mission", "type": "Hydro", "year": 2016, "capacity_kw": 5000.0,
        "org": "Chipole RC Mission", "extra": {"Ownership": "FBO", "District": "Songea Rural"},
    }  # fmt: skip
    rwanda = energy.parse_site(
        {"power_Plan": "Mukungwa", "total_Capa": "12", "Year_of_Co": "0"}, energy.FILES["RWA"][2]
    )
    assert (rwanda["capacity_kw"], rwanda["year"]) == (12_000.0, None)  # MW -> kW; year 0 means unknown
