"""`uv run pipeline ...`"""

import logging
from pathlib import Path

import typer

from waterpoint import config
from waterpoint.pipeline import run

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main(verbose: bool = typer.Option(False, "--verbose", "-v")) -> None:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )


@app.command("load-aois")
def load_aois(
    path: Path | None = typer.Option(None, help="Seed GeoJSON of points [default: data/seed_aois.geojson]"),
) -> None:
    """Create a site (1 km disc) and control (2-5 km ring) AOI per seed point."""
    n = run.load_aois(path)
    typer.echo(f"loaded {n} points -> {2 * n} AOIs into {config.DB_PATH}")


@app.command("load-wpdx")
def load_wpdx(
    country: str = typer.Option("Uganda", help="Country name as WPDx spells it, or 'all'"),
    refresh: bool = typer.Option(False, help="Download again instead of using the cached copy"),
) -> None:
    """Load WPDx water points of one country into the water_point table."""
    from waterpoint.pipeline import wpdx

    if country.lower() == "all":
        n = wpdx.load_all(refresh, echo=typer.echo)
    else:
        n = wpdx.load_wpdx(country, refresh)
    typer.echo(f"loaded {n} water points for {country} into {config.DB_PATH}")
    wpdx.water_points_to_interventions(echo=typer.echo)


@app.command("add-water-points")
def add_water_points(wpdx_ids: list[str] = typer.Argument(..., help="WPDx ids, e.g. 6GHJM2XH+PWG")) -> None:
    """Create site and control AOIs for real water points (then run `compute`)."""
    n = run.add_water_points(wpdx_ids)
    typer.echo(f"added {n} water points -> {2 * n} AOIs")


@app.command("add-ngo-sites")
def add_ngo_sites(per_org: int = typer.Option(3, help="Places per NGO, largest budget first")) -> None:
    """Create site and control AOIs at precise NGO activity locations (then `compute ntl --aoi sector:ngo`)."""
    sites, orgs = run.add_ngo_sites(per_org)
    typer.echo(f"{sites} sites of {orgs} NGOs -> {2 * sites} AOIs")


@app.command("export-sites")
def export_sites(
    aoi: str = typer.Option("sector:ngo", help="Which areas: 'all', 'sector:<name>' or a point id"),
    out: Path = typer.Option(config.DATA_DIR / "transfer", help="Folder for the two Parquet files"),
) -> None:
    """Write analysed sites and their indicator values to files, to carry to another database."""
    from waterpoint.pipeline import transfer

    areas, values = transfer.export(aoi, out)
    typer.echo(f"{areas} areas and {values} values -> {out}")


@app.command("import-sites")
def import_sites(source: Path = typer.Argument(..., help="Folder written by export-sites")) -> None:
    """Add exported sites to this database without touching anything else, then recompute
    the contribution tables."""
    from waterpoint.pipeline import transfer

    areas, values = transfer.load(source, echo=typer.echo)
    typer.echo(f"added {areas} areas and {values} values")


@app.command("remove-points")
def remove_points(point_ids: list[str] = typer.Argument(..., help="Point ids (seed id or WPDx id)")) -> None:
    """Remove points' AOIs and their indicator values from the database."""
    typer.echo(f"removed {run.remove_points(point_ids)} AOIs")


@app.command("load-regions")
def load_regions(
    countries: list[str] = typer.Option(
        None, "--country", help="ISO3 code, repeatable [default: UGA KEN TZA RWA ETH]"
    ),
    refresh: bool = typer.Option(False, help="Download again instead of using the cached copy"),
) -> None:
    """Load district and province boundaries (geoBoundaries) into the region table."""
    from waterpoint.pipeline import regions

    n = regions.load_regions(countries or None, refresh, echo=typer.echo)
    typer.echo(f"loaded {n} regions")


@app.command("load-iati")
def load_iati(
    countries: list[str] = typer.Option(
        None, "--country", help="ISO3 code, repeatable [default: UGA KEN TZA RWA ETH]"
    ),
    refresh: bool = typer.Option(False, help="Download again instead of using the cached copy"),
) -> None:
    """Load IATI aid activities (who works where, in which sector) as interventions."""
    from waterpoint.pipeline import iati

    n = iati.load_iati(countries or None, refresh, echo=typer.echo)
    typer.echo(f"loaded {n} intervention rows from IATI")


def _bbox(text: str | None):
    from waterpoint.pipeline import markov

    return markov.parse_bbox(text) if text else None


@app.command("compute-walk-accessibility")
def compute_walk_accessibility(
    country: str = typer.Option(..., help="ISO2 code, e.g. UG; names the cached road graph"),
    bbox: str = typer.Option(None, help='"minx,miny,maxx,maxy"; without it, the whole country'),
    n_walks: int = typer.Option(500, help="Random walks per site"),
    max_steps: int = typer.Option(200, help="Moves per walk"),
) -> None:
    """Random-walk accessibility of libraries from the analysed sites, one snapshot
    (pipeline/markov.py). A whole country is usually too large to download; use --bbox."""
    from waterpoint.db import core as db
    from waterpoint.pipeline import markov

    with db.connect() as con:
        typer.echo(markov.compute_walk_accessibility(con, country, n_walks, max_steps, _bbox(bbox)))


@app.command("compute-walk-accessibility-by-year")
def compute_walk_accessibility_by_year(
    country: str = typer.Option(..., help="ISO2 code, e.g. UG; names the cached road graph"),
    years: str = typer.Option("2016-2026", help="First and last year, e.g. 2016-2026"),
    bbox: str = typer.Option(None, help='"minx,miny,maxx,maxy"; without it, the whole country'),
    n_walks: int = typer.Option(500, help="Random walks per site"),
    max_steps: int = typer.Option(200, help="Moves per walk"),
) -> None:
    """The same per year, with the libraries OpenStreetMap had at the end of each year
    (from the ohsome API)."""
    from waterpoint.db import core as db
    from waterpoint.pipeline import markov

    first, _, last = years.partition("-")
    span = range(int(first), int(last or first) + 1)
    with db.connect() as con:
        typer.echo(
            markov.compute_walk_accessibility_by_year(
                con, country, span, n_walks=n_walks, max_steps=max_steps, bbox=_bbox(bbox)
            )
        )


@app.command("compute-site-access")
def compute_site_access(
    sites: list[str] = typer.Option(..., "--site", help="Point id of an analysed site, repeatable"),
) -> None:
    """Walking time to the nearest health facility at single sites: travel-time grid,
    shortest route and random walk side by side (pipeline/access.py)."""
    from waterpoint.pipeline import access

    for point_id in sites:
        try:
            access.compute_site(point_id, echo=typer.echo)
        except Exception as exc:  # noqa: BLE001  one site must not stop the others
            typer.echo(f"  {point_id}: FAILED {type(exc).__name__}: {str(exc)[:200]}")


@app.command("load-ngo")
def load_ngo() -> None:
    """Load the cleaned NGO activity dataset (data/ngo/) into the map's activity layer."""
    from waterpoint.pipeline import ngo_load

    typer.echo(f"loaded {ngo_load.load_ngo(echo=typer.echo)} NGO activity rows")


@app.command("compute-contribution")
def compute_contribution() -> None:
    """Test per organisation whether its districts improved, and its share of them."""
    from waterpoint import contribution
    from waterpoint.db import core as db

    db.init_db()
    with db.connect() as con:
        contribution.compute(con, echo=typer.echo)


@app.command("compute-regions")
def compute_regions(
    indicator: str = typer.Option(
        ..., help="forest | ntl_mean | ndvi_mean | rain_mm | health_access | population | all"
    ),
    countries: list[str] = typer.Option(
        None, "--country", help="ISO3 code, repeatable [default: all loaded]"
    ),
    workers: int = typer.Option(3, help="Districts computed in parallel"),
    level: int = typer.Option(
        2, help="2 = districts; 1 = provinces, for countries without district boundaries"
    ),
) -> None:
    """Compute yearly outcome and context indicators per district in Earth Engine (resumable)."""
    from waterpoint.pipeline import region_indicators

    names = list(region_indicators.INDICATORS) if indicator == "all" else [indicator]
    failed = 0
    for name in names:
        failed += region_indicators.compute_regions(
            name, countries or None, level=level, workers=workers, echo=typer.echo
        )[1]
    if failed:
        raise typer.Exit(code=1)


@app.command("load-forest")
def load_forest(
    refresh: bool = typer.Option(False, help="Download again instead of using the cached copy"),
) -> None:
    """Load forest carbon projects (reforestation, avoided deforestation) as interventions."""
    from waterpoint.pipeline import forest

    typer.echo(f"loaded {forest.load_forest_projects(refresh, echo=typer.echo)} forest projects")
    typer.echo(
        f"created sites and control rings for {forest.add_forest_aois(echo=typer.echo)} project boundaries"
    )


@app.command("load-energy")
def load_energy(
    refresh: bool = typer.Option(False, help="Download again instead of using the cached copy"),
) -> None:
    """Load mini-grids and small power plants (WRI Energy Access Explorer) as interventions."""
    from waterpoint.pipeline import energy

    typer.echo(f"loaded {energy.load_energy_sites(refresh, echo=typer.echo)} electrification sites")
    n = run.add_intervention_aois("energy", min_start_year=2015)  # night lights start in 2014
    typer.echo(f"created sites and control rings for {n} sites that started in 2015 or later")


@app.command("load-wealth")
def load_wealth(
    refresh: bool = typer.Option(False, help="Download again instead of using the cached copy"),
) -> None:
    """Load Meta's Relative Wealth Index as a district indicator (context, single snapshot)."""
    from waterpoint.pipeline import wealth

    typer.echo(f"loaded the wealth index for {wealth.load_wealth(refresh, echo=typer.echo)} districts")


@app.command()
def compute(
    indicator: str = typer.Option(..., help=" | ".join(run.INDICATORS)),
    aoi: str = typer.Option("all", help="AOI id, parent point id, or 'all'"),
    workers: int = typer.Option(1, help="AOIs fetched in parallel (only helps on a fast link)"),
) -> None:
    """Fetch and store an indicator time series (idempotent, cached on disk)."""
    if indicator not in run.INDICATORS:
        raise typer.BadParameter(f"expected one of {', '.join(run.INDICATORS)}", param_hint="--indicator")
    status = run.compute(indicator, aoi, workers=workers, echo=typer.echo)
    if status != "ok":
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
