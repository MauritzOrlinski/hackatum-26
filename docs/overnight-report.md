# Overnight run: multi-sector data collection (2026-11-28)

Working notes, written as the run progresses. The summary at the top is filled in last.

## Scope agreed before the run

- Countries: Uganda, Kenya, Tanzania, Rwanda, Ethiopia.
- Open sources only; sources needing an account or key are listed, not used.
- Outcomes that cannot be traced to one organisation are shared by reported budget,
  equally where a budget is missing, and always labelled as shared.
- Local commits per finished part. Nothing pushed or deployed.

## Log

### Data model (done)

New sector-neutral tables next to the water point ones: `region` (districts and provinces),
`organisation`, `intervention` (one row per activity, sector and place), `intervention_org`
(every organisation and role on an activity), `intervention_area` (project boundaries) and
`region_indicator` (yearly outcomes per district). The view `region_sector_org` applies the
sharing rule.

### District boundaries (done)

geoBoundaries, open. 798 regions: 705 at district level (Uganda 151 counties as of 2006, Kenya 290
sub-counties, Tanzania 170 districts, Rwanda 30, Ethiopia 64 zones) plus 93 provinces.
Ethiopia's level 2 is zones, which are much larger than districts elsewhere.

### NGO directory: IATI (done for UGA, KEN, RWA; TZA and ETH rerun)

Open access points: IATI Datastore Classic (activities) and d-portal (coordinates). No key.

- Only about a fifth to a third of activities report coordinates, so most cannot be placed in a district.
- Only about half report any budget.
- A third of rows name the country only on transactions; kept and flagged.
- In about a third of rows the organisation name, ref and type lists have different lengths, so
  they cannot be paired by position; in those rows organisations are keyed by name only.
- Organisation types are whatever the reporter wrote (e.g. the African Development Bank codes
  the company KivuWatt as government).
- Budgets overcount: the same money is reported by donor, intermediary and implementer, and
  parent activities contain their children.
- The first all-country run failed on a database lock while district indicators were being
  written at the same time; fixed by waiting longer for the lock, and rerun.

### Forest projects (done)

- Karnik et al. 2024 boundary database (Zenodo, CC-BY): 33 projects with polygons, developer and
  start date. Kenya 13, Uganda 11, Tanzania 5, Ethiopia 3, Rwanda 1. TIST is 15 of the 33.
- Berkeley Voluntary Registry Offsets Database v2026-08 (CC BY): 70 further forestry projects with
  developer but country only; start year known for 4 of them.
- Not usable without an account or blocked: Verra registry API (app shell, Okta sign-in), Gold
  Standard public API (Cloudflare block for scripts), Plan Vivo and TerraMatch (no open list).
- Hansen `gain` covers 2000-2012 only, so it cannot measure regrowth for recent projects.

