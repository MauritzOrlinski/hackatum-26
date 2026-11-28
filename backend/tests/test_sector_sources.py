"""Parsers of the sector sources (no network)."""

from datetime import date

from waterpoint.pipeline import energy, forest, malaria

AMF_PAGE = """
<table id="MainContent_ucDistributions1_grdDistributions">
<tr class="TableHeaderStyle"><th># LLINs</th><th>Location</th></tr>
<tr class="TableItemStyle"> <td align="right"> 10,821,560 </td><td> &nbsp; <a href="Distribution.aspx?ProposalID=266"> All 4 Regions, 2023 </a> </td>
 <td><img class='flag flag-ug' title='Uganda' /></td><td> Uganda </td><td> Nov-Dec 23 </td>
 <td><img src='images/icon_dist_partner_103.gif' title='NMCP/Various' /></td><td> NMCP/Various </td>
 <td><img src='images/icon_dist_status_7.gif ' title='Distribution complete' alt='status' /></td> </tr>
<tr class="TableItemStyle"> <td align="right"> 2,020 </td><td> <a href="Distribution.aspx?ProposalID=66"> Bunda district </a> </td>
 <td></td><td> Tanzania </td><td> Jul 07-Feb 08 </td><td></td><td> ZDIF </td>
 <td><img src='images/icon_dist_status_7.gif ' title='Distribution complete' alt='status' /></td> </tr>
</table>
"""


def test_amf_table_rows():
    rows = malaria.parse_amf(AMF_PAGE)
    assert [(r["id"], r["nets"], r["location"], r["country"], r["partner"], r["status"]) for r in rows] == [
        ("266", 10_821_560, "All 4 Regions, 2023", "Uganda", "NMCP/Various", "Distribution complete"),
        ("66", 2_020, "Bunda district", "Tanzania", "ZDIF", "Distribution complete"),
    ]
    assert (rows[0]["start"], rows[0]["end"]) == (date(2023, 11, 1), date(2023, 12, 1))
    assert (rows[1]["start"], rows[1]["end"]) == (date(2007, 7, 1), date(2008, 2, 1))


def test_amf_period_formats():
    assert malaria.parse_when("May 07") == (date(2007, 5, 1), date(2007, 5, 1))
    assert malaria.parse_when("Nov 20-Mar 21") == (date(2020, 11, 1), date(2021, 3, 1))
    assert malaria.parse_when("tbc") == (None, None)


def test_place_names_are_compared_without_their_unit_word():
    assert malaria._place_key("Bunda district") == malaria._place_key("BUNDA") == "bunda"
    assert malaria._place_key("Kasese District, ") == "kasese"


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
