#!/usr/bin/env bash
# Build data/app.duckdb from scratch. Every step is idempotent and caches its
# downloads under data/cache/, so the script can be rerun after a failure.
#
# Needs: uv, and Earth Engine access (EE_PROJECT in .env and a login from
# `uv run earthengine authenticate`). Takes about 3 hours on a first run,
# most of it Sentinel-2 downloads for the six wells and district indicators.
set -euo pipefail
cd "$(dirname "$0")/../backend"

# The six Ugandan wells analysed so far (WPDx ids).
WELLS="6GHH9JHF+747 6GHHQQM4+G42 6GHHQWPP+F7F 6GHJM2XH+PWG 6GHJQ3JW+M85 6GHJW385+FM8"

# 1. Sources
uv run pipeline load-regions                # district boundaries (first: water points are placed in them)
uv run pipeline load-wpdx --country all     # 440k water points, ~6 min
uv run pipeline load-iati                   # aid activities
uv run pipeline load-forest                 # forest carbon projects and their sites
uv run pipeline load-energy                 # mini-grids and their sites
uv run pipeline load-wealth                 # relative wealth index per district
uv run pipeline add-water-points $WELLS

# 2. District indicators (Earth Engine, ~1 h)
uv run pipeline compute-regions --indicator all

# 3. Site indicators (Earth Engine)
uv run pipeline compute --indicator forest_loss_pct --aoi sector:forest
uv run pipeline compute --indicator dw_trees --aoi sector:forest
uv run pipeline compute --indicator ntl --aoi sector:energy --workers 3
for well in $WELLS; do
  for indicator in ntl ndvi_dry_modis dw_crops_dry dw_built rain buildings; do
    uv run pipeline compute --indicator "$indicator" --aoi "$well"
  done
  uv run pipeline compute --indicator ndvi_dry --aoi "$well"   # Sentinel-2, ~12 min per well
done
