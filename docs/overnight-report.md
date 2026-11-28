# Overnight run: multi-sector data collection

Night of 27–28 November 2026. Scope agreed beforehand: Uganda, Kenya, Tanzania, Rwanda and
Ethiopia; open sources only; outcomes that cannot be traced to one organisation are shared by
reported budget, equally where a budget is missing; local commits, nothing pushed or deployed.

## Summary

The tool now holds four sectors (water, forest, malaria, energy) in one model, a directory of
about 14,800 organisations with where they work, yearly outcome and context indicators for all
705 districts, and site-level outcomes for 124 real sites. Everything is reproducible with one
command per source.

The main finding is about traceability, and it is sobering:

- **Site registries trace well, aid reporting does not.** Water points, forest carbon projects
  and mini-grids come with a location and usually an organisation. In IATI, the aid sector's
  own registry, only 16–43 % of activities can be placed in a district at all, and a large part
  of those "locations" are placeholders such as the capital.
- **The budget rule rarely applies.** Sharing by budget needs every organisation in a district
  and sector to report one. That holds in a minority of cases (for water: 83 districts by
  budget, 545 equally). Equal sharing then treats an organisation with one activity like one
  with 681.
- **The organisation data is messy.** Names are free text, the same organisation appears under
  several ids, and the organisation type is whatever the reporter typed.

Nothing here estimates impact or ranks anyone. That was deliberately left for after you have
seen what the data supports.

## What is in the database

| Sector | Source | Records | With organisation | In a district | With start date | With budget |
|---|---|---|---|---|---|---|
| Water | WPDx water points | 168,840 | 100 % (installer or reporter) | 100 % | 80 % | 0 % |
| Water | IATI activities | 1,895 | 100 % | 43 % | 100 % | 18 % |
| Forest | Project boundaries (Karnik et al. 2024) | 33 | 100 % | 100 % | 100 % | 0 % |
| Forest | Offsets registry list (Berkeley) | 70 | 100 % | 0 % | 6 % | 0 % |
| Forest | IATI activities | 711 | 100 % | 27 % | 100 % | 28 % |
| Malaria | AMF net distributions | 53 | 100 % | 13 % | 100 % | 0 % |
| Malaria | IATI activities | 407 | 100 % | 27 % | 100 % | 62 % |
| Energy | Mini-grids, small plants (WRI) | 378 | 67 % | 98 % | 47 % | 0 % |
| Energy | IATI activities | 1,154 | 100 % | 34 % | 100 % | 22 % |
| Other sectors | IATI activities | 80,546 | 100 % | 16 % | 100 % | 39 % |

"With organisation" for IATI means an implementer where one is named, otherwise the reporter.

Also loaded:

- **798 regions** (705 districts, 93 provinces) from geoBoundaries.
- **14,842 organisations**, 5,110 of them typed as NGO by their reporters.
- **District indicators, yearly, all 705 districts:** forest loss (2001–2025) and year-2000
  forest area, night lights (2014–2025), NDVI and rainfall (2001–2025), population (2000–2020),
  modelled malaria prevalence, incidence and net use (2000–2025), and Meta's Relative Wealth
  Index (one snapshot, 701 districts).
- **4,461 independent observations:** 3,541 measured malaria survey points and 920 DHS regional
  estimates of net ownership and malaria in children.
- **Site-level outcomes:** yearly forest loss and tree cover for 28 forest projects and a ring
  1–5 km outside each; monthly night lights since 2014 for 90 electrification sites that started
  in 2015 or later, each with a control ring.

## Where organisations can be traced to a district

Districts with at least one located organisation, out of 705:

| Sector | Districts | Shared by budget | Shared equally |
|---|---|---|---|
| Water | 628 | 83 | 545 |
| Energy | 440 | 156 | 284 |
| Forest | 205 | 111 | 94 |
| Malaria | 14 | 4 | 10 |

Malaria is the weak one: net campaigns are reported nationally ("All 4 Regions, 2023"), so only
14 districts have a traceable malaria actor.

## In the app

- Sites of all three site-level sectors are on the map. Clicking one shows charts for its sector:
  forest loss and tree cover for forest projects, night lights for electrification sites.
- **New: click anywhere else on the map** to open the district: its indicators for 2015, 2020 and
  2025, and the organisations with located activities there, by sector, with their share.
- Checked in the browser on the Chyulu Hills REDD+ project and on Soroti district.

## Problems found, and what I did about them

**IATI**

- A research lab (AidData) republishes other donors' projects with coordinates and showed up as
  the main "organisation" in districts, with shares up to 95 %. It is now excluded as an actor.
  There may be other republishers I did not catch.
- 16,790 of 40,154 located IATI rows use a coordinate shared by 25 or more activities, i.e. a
  capital or head office. They are excluded from the sharing rule.
- A third of activities name the country only on their transactions. Kept and flagged; their
  budget is not split by country.
- In about a third of rows, organisation names, refs and types cannot be paired by position.
  Those organisations are keyed by name only, without a type.
- Budgets overcount: the same money is reported by donor, intermediary and implementer, and
  parent activities contain their children. Not corrected.

**Organisations**

- No entity resolution. "World Bank" exists under an official ref and under its name, and
  spelling variants stay separate.
- Types are unreliable: World Vision is typed "government" because the first reporter coded it
  so. The source data is like this; I did not hand-correct it.

**Forest**

- The boundary file carries a height coordinate that Earth Engine's client rejects as "invalid
  geometry". Dropped at load.
- 5 of the 33 projects (Komaza and four TIST programmes in Kenya) are scattered over thousands
  of smallholder plots and are too fragmented to compute; they are loaded but have no outcomes.
- The forest loss data's "gain" layer ends in 2012, so regrowth is measured with tree cover
  share from Dynamic World (2016 on) instead.
- Some start dates in the boundary file look day-first; unreadable ones are left empty and the
  original text is kept.

**Malaria**

- The modelled malaria maps use net coverage as a model input, so comparing them with net
  distributions is partly circular. They are stored and labelled as modelled; the survey points
  and DHS estimates are the independent outcomes.
- Survey points are sparse and old: Uganda's end in 2015, Rwanda has two.
- DHS estimates are by survey region, which is larger than a district and not matched to our
  regions.
- Only 7 of 53 AMF distributions could be matched to a district or province by name.

**Energy**

- Only Tanzania and Rwanda give a start year and an organisation. Uganda's 46 and Ethiopia's 108
  mini-grids have neither year, so no before/after is possible for them.
- No mini-grid file for Kenya could be fetched by script.
- Licences differ per file; Rwanda's is "all rights reserved" and Ethiopia's "copyright
  reserved". Check before publishing those.

**Infrastructure**

- The database is now 163 MB, above GitHub's 100 MB file limit, so it is no longer committed.
  **This breaks the Render plan as written**, which baked the committed database into the
  image. Deployment needs a slimmed export or a different way to ship data.
- Earth Engine refuses more than a few aggregations at once. The providers now compute all
  periods of an indicator in one aggregation and retry when the service is busy.
- Two loads running at once lost a database lock and one crashed; connections now wait up to two
  minutes for the lock.
- Tree cover for the ring around the Bale Mountains project (3,000 km², the largest) timed out
  in Earth Engine at 10 m. Areas above 1,500 km² are now computed at 30 m, and it completed.
  All 28 forest sites and rings have both indicators.
- One of the 12 Sentinel-2 AOIs for the six wells failed on a network error during the night; a
  rerun completed it, so all six wells now have every indicator.

## First descriptive look (not an impact estimate)

For the 14 forest projects that started between 2005 and 2020, average yearly loss of year-2000
forest was 0.53 % before and 0.57 % after the start inside the project areas, and 0.55 % before
and 0.60 % after in the rings outside. Both rose slightly and by a similar amount. That is 14
projects with no adjustment for anything, so it shows only that the pipeline produces the
comparison, not whether the projects work.

## Sources that need a free account or key

Not used tonight. I list these from memory and did not check each one's current terms.

| Source | What it would add | Access |
|---|---|---|
| HDX Humanitarian API (operational presence, "who does what where") | Which organisations work in which district, by sector. The best fix for the traceability gap, for humanitarian actors. | Free; needs an app identifier that contains an email address |
| DHS Program microdata with cluster GPS | Survey outcomes (water fetching time, child illness, wealth) at village-cluster level instead of large regions | Free registration with a project description; approval takes days |
| IATI Datastore official API | The full registry including transactions, which the open mirror only summarises; better budgets | Free subscription key |
| ACLED | Conflict events by place and date, as a control: violence changes outcomes and where NGOs can work | Free account and key |
| Verra and Gold Standard registries | Many more forest projects, with boundary files | Verra: sign-in; Gold Standard: works in a browser, blocks scripts |
| energydata.info downloads | Kenya mini-grids and off-grid service areas, an older Tanzania list | No account, but a browser check blocks scripts; manual download works |
| Uganda and Rwanda energy ministry map services | Official mini-grid and generator layers | Token from the agency |

Open but not obtained: the district lists of AMF's large campaigns. A campaign page says, for
example, "53 districts (of 111)" but loads the list with a script after the page opens, so a
plain download does not contain it. It would need a browser-driven fetch, or asking AMF for the
data, and would place Uganda's national net campaigns in districts.

## Suggested next steps

1. **Decide the sharing rule for site registries.** Where budgets are missing but sites are
   counted (water points, mini-grids), sharing by number of sites is fairer than equal shares.
   The view already carries the activity count.
2. **Get the HDX and DHS access.** They address the two weakest points: who works where, and
   independent outcomes.
3. **Clean the organisations**: merge duplicates and fix types for the few hundred that matter.
4. **Decide how the app gets its data** now that the database cannot live in the repository.
5. Only then: the before/after-against-control analysis per sector, starting with electrification
   in Tanzania (71 sites with year and operator) and forest projects, where the data is cleanest.

## How to reproduce

```sh
cd backend
uv run pipeline load-regions
uv run pipeline load-wpdx --country all
uv run pipeline load-iati
uv run pipeline load-forest
uv run pipeline load-malaria
uv run pipeline load-energy
uv run pipeline load-wealth
uv run pipeline compute-regions --indicator all
uv run pipeline compute --indicator forest_loss_pct --aoi sector:forest
uv run pipeline compute --indicator dw_trees --aoi sector:forest
uv run pipeline compute --indicator ntl --aoi sector:energy --workers 3
```

Downloads are cached under `data/cache/` (about 1 GB), so reruns are fast.
