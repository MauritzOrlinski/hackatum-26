# Economic data: which sources are in, and which need you to register

Checked on 28 November 2026 by fetching each source. "In" means `backend/src/waterpoint/pipeline/econ.py`
loads it; the outputs are in `data/econ/`.

| Source | Status | Access | Licence and terms |
|---|---|---|---|
| Meta Relative Wealth Index (HDX) | **In**: 1,031,994 tiles, 50 countries | Open, no account. No file for Seychelles, Somalia, South Sudan, Sudan | CC BY-NC 4.0: no commercial use |
| OpenStreetMap financial services (HOT export) | **In**: 58,350 places, 54 countries | Open, no account | ODbL: attribute OpenStreetMap, share derived databases alike |
| AidData Global Chinese Development Finance, geocoded v3 | Open, **not loaded yet** | GitHub release, 496 MB GeoPackage, mostly polygons; its precision field needs cleaning | ODC-By 1.0, geometries ODbL |
| Kiva loans | **Not loaded: needs your decision** | The snapshot download is broken (the host serves a foreign TLS certificate). The API works without a key | Developer terms: non-commercial, no sharing with third parties, local copies must be kept in sync, and one clause limits storage to 30 days |
| FSP Maps (Kenya, Tanzania, Uganda, Nigeria) | **Gone** | fspmaps.com is now an unrelated gambling site. FSD Kenya's 2013 and 2015 mappings are on Harvard Dataverse behind a guestbook form | "shall not be redistributed" without FSD Kenya's agreement |
| DHS surveys with GPS | **Needs registration** | Account plus approval per country, 24–48 hours | DHS terms; do not re-identify displaced clusters |
| LSMS-ISA (World Bank) | **Needs registration** | Free login at microdata.worldbank.org | Public use files after registering |
| Afrobarometer geocoded (rounds 1–6) | **Needs a request form** | Request to Afrobarometer, "expect delays" | Afrobarometer data use policy |
| Global Data Lab subnational HDI | **Needs registration** for the files | The HTML tables are public; the matching shapefile is not | Non-commercial, cite the Global Data Lab |
| IPUMS International | **Needs registration** | Not checked further | |
| Global Findex, ILOSTAT, IMF Financial Access Survey | Not loaded | National benchmarks only, for calibration | |

## What this means for the brief

- The **measured outcomes** in the brief (wealth, employment, bank accounts, consumption, credit) all come from
  DHS and LSMS-ISA. Without a registration there is no measured economic outcome, only the modelled wealth
  index and the OpenStreetMap places.
- The **spatial rules for displaced survey clusters** (2 km urban and 5 km rural buffers, weighting by overlap
  and population) are therefore not implemented yet: there is nothing to apply them to, and code for file
  formats we cannot open would be untested.
- **Loans**: the only loan source is Kiva, and it is not loaded (see above).

## To add DHS or LSMS-ISA

1. Register at dhsprogram.com (request the GPS datasets too) or microdata.worldbank.org and download the files.
2. Put them under `data/cache/econ/dhs/<country>/` or `data/cache/econ/lsms/<country>/`.
3. Tell me they are there; the loader is written against the real files, with the buffer rule from the brief.

## Things to know about what is in

- **Relative Wealth Index**: relative within a country, never compare raw values across countries. It is a
  model trained on DHS surveys and satellite imagery, so it is correlated with night lights and with DHS and
  is not independent validation. Single snapshot, dated 2021.
- **OpenStreetMap places**: a snapshot of what volunteers have mapped (export of November 2026), not a survey.
  Kenya has about 190 mobile money agents mapped out of well over 100,000 in reality. Counts say where mappers
  have been as much as where services are.
