#!/usr/bin/env bash
# Load all open-access data sources (no Earth Engine needed).
# DuckDB allows one writer at a time, so steps run sequentially.
# Idempotent: cached downloads are reused; already-loaded rows are upserted.
set -euo pipefail
cd "$(dirname "$0")/../backend"
PIPELINE=".venv/bin/pipeline"
step() { echo; echo "=== $(date +%H:%M:%S) $* ==="; }

step "water points (all countries, resumes from cache)"
$PIPELINE load-wpdx --country all

step "copy water points into interventions table"
# water_points_to_interventions is called inside load-wpdx, but we also need
# regions loaded first so district assignment works - already done.

step "IATI aid activities + organisations (UGA KEN TZA RWA ETH)"
$PIPELINE load-iati --country UGA
$PIPELINE load-iati --country KEN
$PIPELINE load-iati --country TZA
$PIPELINE load-iati --country RWA
$PIPELINE load-iati --country ETH

step "forest carbon projects (Zenodo boundaries + Berkeley list)"
$PIPELINE load-forest

step "energy sites (WRI mini-grids / power plants)"
$PIPELINE load-energy

step "relative wealth index (Meta / HDX, 50 countries)"
$PIPELINE load-wealth

step "done — all open-access sources loaded"
