#!/usr/bin/env bash
# Extend the database from the first five countries to all of Africa.
# Every step is idempotent and resumable; a failing country is reported and skipped.
# Takes many hours, mostly Earth Engine computing the district indicators.
cd "$(dirname "$0")/../backend"

step() { echo; echo "=== $(date +%H:%M:%S) $* ==="; }

step "district boundaries"
uv run pipeline load-regions

step "water points -> organisations and districts"
uv run pipeline load-wpdx --country all

step "forest carbon projects"
uv run pipeline load-forest

step "aid activities (IATI), one country at a time"
for iso3 in $(uv run python -c "from waterpoint.countries import AFRICA; print(' '.join(AFRICA))"); do
  uv run pipeline load-iati --country "$iso3" || echo "FAILED: load-iati $iso3"
done

step "district indicators (Earth Engine)"
uv run pipeline compute-regions --indicator all

step "done"
