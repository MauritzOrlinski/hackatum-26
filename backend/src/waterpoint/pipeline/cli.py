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
    path: Path | None = typer.Option(
        None, help="Seed GeoJSON of points [default: data/seed_aois.geojson]"
    ),
) -> None:
    """Create a site (1 km disc) and control (2-5 km ring) AOI per seed point."""
    n = run.load_aois(path)
    typer.echo(f"loaded {n} points -> {2 * n} AOIs into {config.DB_PATH}")


@app.command()
def compute(
    indicator: str = typer.Option(..., help="ndvi_dry | ntl"),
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
