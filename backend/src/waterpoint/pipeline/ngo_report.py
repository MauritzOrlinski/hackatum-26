"""NGO activities in Africa, step 3: the coverage report for the cleaned dataset.

Reads what ngo_dataset.py wrote to data/ngo/ and writes coverage_report.md and
final_points.png next to it.

Run with: uv run python -m waterpoint.pipeline.ngo_report
"""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from waterpoint import countries
from waterpoint.pipeline.ngo_dataset import AFRICA_ISO2, OUT, REF, km_between

STEPS = ["raw", "non_physical", "precision_1_to_3", "start_date", "coordinates", "exactness",
         "placeholder", "duplicate", "final"]  # fmt: skip
NEAR_CAPITAL_KM = 10
NAME = {iso2: countries.NAME[iso3] for iso3, iso2 in countries.ISO2.items()}


def _table(frame: pd.DataFrame) -> str:
    """A markdown table; whole numbers without decimals, missing cells empty."""

    def cell(value) -> str:
        if pd.isna(value):
            return ""
        if isinstance(value, float) and value == int(value):
            return f"{int(value):,}"
        return f"{value:,}" if isinstance(value, int) else str(value)

    lines = ["| " + " | ".join(map(str, frame.columns)) + " |", "|" + "---|" * len(frame.columns)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return "\n".join(lines)


def _capitals() -> dict[str, tuple[float, float]]:
    features = json.loads((REF / "capitals.geojson").read_text())["features"]
    return {
        f["properties"]["iso_a2"]: (f["properties"]["latitude"], f["properties"]["longitude"])
        for f in features
        if f["properties"]["featurecla"] == "Admin-0 capital" and f["properties"]["iso_a2"] in AFRICA_ISO2
    }


def _steps_by_source(steps: pd.DataFrame, value: str) -> pd.DataFrame:
    wide = steps.pivot_table(index="source", columns="step", values=value, aggfunc="sum", min_count=1)
    return wide.reindex(columns=[s for s in STEPS if s in wide.columns]).reset_index()


def _map(final: pd.DataFrame, capitals: dict) -> None:
    located = final[final["lat"].notna()]
    fig, ax = plt.subplots(figsize=(9, 10), dpi=150)
    groups = [("hdx_3w", "#f47230", "HDX operational presence (admin centroid)"),
              ("aiddata", "#8a8a8a", "AidData benchmark"), ("iati", "#257de0", "IATI, NGO activities")]  # fmt: skip
    for prefix, color, label in groups:
        part = located[located["source"].str.startswith(prefix)]
        ax.scatter(part["lon"], part["lat"], s=2, color=color, alpha=0.35, linewidths=0,
                   label=f"{label} ({len(part):,})")  # fmt: skip
    ax.scatter([c[1] for c in capitals.values()], [c[0] for c in capitals.values()], s=28,
               facecolors="none", edgecolors="#14161a", linewidths=0.8, label="Capital")  # fmt: skip
    ax.set_xlim(-20, 53)
    ax.set_ylim(-36, 39)
    ax.set_aspect("equal")
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.set_title("Final rows by source")
    ax.grid(color="#e5e7ec", linewidth=0.5)
    legend = ax.legend(loc="lower left", frameon=True, markerscale=4)
    for handle in legend.legend_handles:
        handle.set_alpha(1)
    fig.savefig(OUT / "final_points.png", bbox_inches="tight")
    plt.close(fig)


def report(echo=print) -> None:
    final = pd.read_csv(OUT / "ngo_activities.csv", dtype={"sector_code": str}, low_memory=False)
    steps = pd.read_csv(OUT / "cleaning_steps.csv")
    coverage = json.loads((OUT / "coverage.json").read_text())
    capitals = _capitals()
    iati = final[final["source"] == "iati"]

    out = ["# NGO activities in Africa: coverage report", ""]
    out += [f"{len(final):,} rows, one per activity and location: "
            + ", ".join(f"{n:,} {source}" for source, n in final["source"].value_counts().items()) + ".", ""]  # fmt: skip

    out += ["## Rows left after each cleaning step, by source", "",
            ("Steps run left to right. Before `coordinates` an activity has no row yet, so that part "
            "counts activities; an activity in several African countries is counted in each."), "",
            "### Activities", "", _table(_steps_by_source(steps, "activities")), "",
            "### Rows (activity and location)", "", _table(_steps_by_source(steps, "rows")), ""]  # fmt: skip

    before = coverage["iati_activities_before_coordinates"]
    usable = coverage["iati_activities_with_usable_coordinates"]
    out += ["## Share of activities with usable coordinates (IATI)", "",
            f"- NGO activities in Africa with a start date, after the non-physical rule: {before:,}",
            f"- without any location element: {coverage['iati_activities_without_any_location']:,}",
            f"- with a location but no coordinates: {coverage['iati_activities_location_without_coordinates']:,}",
            f"- with coordinates inside an African country: {usable:,} ({usable / before:.0%})",
            (f"- in the final dataset, after exactness, placeholder and duplicate rules: "
            f"{iati['activity_id'].nunique():,} ({iati['activity_id'].nunique() / before:.0%})"),
            f"- rows with coordinates outside Africa (all sources): {coverage['rows_with_coordinates_outside_africa']:,}",
            ""]  # fmt: skip

    iati_steps = steps[steps["source"] == "iati"]
    activities = iati_steps.pivot_table(
        index="country_iso2", columns="step", values="activities", aggfunc="sum"
    )
    rows = iati_steps.pivot_table(index="country_iso2", columns="step", values="rows", aggfunc="sum")
    by_country = pd.DataFrame({
        "country": [NAME.get(c, c) for c in activities.index],
        "activities raw": activities.get("raw"),
        "not non-physical": activities.get("non_physical"),
        "with start date": activities.get("start_date"),
        "with coordinates": activities.get("coordinates"),
        "final activities": activities.get("final"),
        "rows with coordinates": rows.get("coordinates"),
        "after exactness": rows.get("exactness"),
        "after placeholder": rows.get("placeholder"),
        "final rows": rows.get("final"),
    }).sort_values("activities raw", ascending=False)  # fmt: skip
    out += ["## IATI by country", "", _table(by_country), ""]

    others = steps[(steps["source"] != "iati") & steps["country_iso2"].notna()]
    wide = others.pivot_table(index=["source", "country_iso2"], columns="step", values="rows", aggfunc="sum")
    wide = wide.reindex(columns=[s for s in STEPS if s in wide.columns]).reset_index()
    wide["country_iso2"] = wide["country_iso2"].map(lambda c: NAME.get(c, c))
    out += [
        "## AidData and HDX by country (rows)",
        "",
        _table(wide.rename(columns={"country_iso2": "country"})),
        "",
    ]

    def near_capital(row) -> bool:
        capital = capitals.get(row["country_iso2"])
        return bool(capital) and km_between(row["lat"], row["lon"], *capital) <= NEAR_CAPITAL_KM

    located = iati[iati["lat"].notna()].copy()
    located["near"] = located.apply(near_capital, axis=1)
    cluster = located.groupby("country_iso2")["near"].agg(rows="size", near_capital="sum").reset_index()
    cluster["share"] = (100 * cluster["near_capital"] / cluster["rows"]).round().astype(int).astype(
        str
    ) + " %"
    cluster["country_iso2"] = cluster["country_iso2"].map(lambda c: NAME.get(c, c))
    cluster = cluster.sort_values("near_capital", ascending=False).head(15)
    out += ["## Clustering in capitals (IATI, final rows)", "",
            (f"{located['near'].mean():.0%} of the final IATI rows lie within {NEAR_CAPITAL_KM} km of the capital. "
            "Points within 1 km were removed as placeholders; the rest may be real work in the capital "
            "or an office address. The 15 countries with the most such rows:"), "",
            _table(cluster.rename(columns={"country_iso2": "country", "near_capital": f"within {NEAR_CAPITAL_KM} km"})),
            "", "![Final points](final_points.png)", ""]  # fmt: skip

    years = final[final["source"] == "iati"].drop_duplicates(["activity_id", "country_iso2"]).copy()
    years["year"] = pd.to_numeric(years["start_date"].str[:4], errors="coerce")
    years = years[years["year"].between(2000, 2026)]
    table = years.pivot_table(
        index="country_iso2", columns="year", values="activity_id", aggfunc="count", fill_value=0
    )
    table.columns = [str(int(c)) for c in table.columns]
    table.insert(0, "total", table.sum(axis=1))
    table = table.sort_values("total", ascending=False).reset_index()
    out += ["## Activities per start year and country (IATI, final, 2000-2026)", "", _table(table), ""]

    budget = final[final["budget_usd"].notna()]
    out += ["## Budgets and precision", "",
            f"- rows with a budget: {len(budget):,} of {len(final):,}",
            "- budget source: " + ", ".join(f"{k} {v:,}" for k, v in final["budget_source"].value_counts().items()),
            "- split method: " + ", ".join(f"{k} {v:,}" for k, v in final["budget_split_method"].value_counts().items()),
            "- location precision: " + ", ".join(f"{k} {v:,}" for k, v in final["location_precision"].value_counts().items()),
            "- date type: " + ", ".join(f"{k} {v:,}" for k, v in final["date_type"].value_counts().items()),
            f"- rows with an ADM2 P-code: {final['admin2_pcode'].notna().sum():,}",
            ""]  # fmt: skip

    _map(final, capitals)
    (OUT / "coverage_report.md").write_text("\n".join(out), encoding="utf-8")
    echo(f"wrote {OUT / 'coverage_report.md'} and final_points.png")


if __name__ == "__main__":
    report()
