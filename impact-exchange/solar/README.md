# Solar check: finding solar panels in satellite images

NGOs report solar installations: mini-grids, panels on schools and clinics. This folder
holds the detector that checks such a report from space. It finds solar arrays in a very
high resolution (VHR) satellite image of the project site from before the project and one
from after. The exchange then compares the capacity that was added with the capacity the
NGO reports (see "Solar check" in the main README).

```
labels (figshare) + image chips (Maxar)
        │  prepare_dataset.py     YOLO dataset, one image tile held out for validation
        ▼
   train.py                       fine-tunes YOLOv8n, gives best.pt
        ▼
   detect.py                      before and after image of a site → SB.GRID.json
        ▼
   exchange                       Committee → Solar check, or tools/import_solar.py
```

The exchange itself does not need any of this: it runs on plain Python. Only training and
detection need the packages in `requirements.txt` (ultralytics brings PyTorch).

## Training data

Clark & Pacifici (Maxar), *A solar panel dataset of very high resolution satellite imagery
to support the Sustainable Development Goals*, Scientific Data 10, 636 (2023),
https://doi.org/10.1038/s41597-023-02539-8

- 2,542 labelled solar arrays in one WorldView-3 image over southern Germany
  (18 September 2020), at the native 31 cm and as 15.5 cm "HD" chips.
- An array is a group of at least three panels. Ground-mounted solar farms are labelled
  row by row. One or two panels on a roof count as "not solar".
- Labels: https://doi.org/10.6084/m9.figshare.22081091 (text files, YOLO style:
  `category x_center y_center width height`; category 0 = confirmed in Google Earth,
  1 = moderate, 2 = low confidence).
- Image chips: from Maxar after registering with name, e-mail, affiliation and country:
  https://resources.maxar.com/product-samples/15-cm-hd-and-30-cm-view-ready-solar-panels-germany
  Each of us registers ourselves.
- Licence: the imagery is CC BY-NC 4.0. Fine for the hackathon and for research, not for
  a commercial product without a licence from Maxar. Anything that shows the imagery
  needs Maxar's attribution statement (section "Attributing satellite imagery" in the paper).

## Running it

```bash
pip install -r solar/requirements.txt

# 1. dataset: native 31 cm chips, tile 3 held out, possible glass roofs (category 2) dropped
python3 solar/prepare_dataset.py --labels data/labels --images data/chips --out datasets/solar

# 2. training (use a GPU; a free Colab T4 is enough)
python3 solar/train.py --data datasets/solar/data.yaml

# 3. detection on a project site, before and after
python3 solar/detect.py --weights runs/detect/solar/weights/best.pt --symbol SB.GRID \
    --exchange http://127.0.0.1:8000 \
    --before imagery/sb_grid_2024.tif --before-date 2024-03-14 \
    --after imagery/sb_grid_2026.tif --after-date 2026-06-02 \
    --source "WorldView-3" --out results/SB.GRID.json

# 4. into the exchange (or upload the file under Committee → Solar check)
python3 tools/import_solar.py results/SB.GRID.json
```

Why tile 3 is held out: every chip is centred on one array, so neighbouring chips overlap
a lot. A random split would put almost the same picture into training and validation and
make the model look better than it is.

`detect.py` reads GeoTIFFs (with rasterio) or PNG/JPEG plus `--before-bounds` and
`--after-bounds` (`west,south,east,north` in degrees). It reads only the area around the
site, resizes it to the 31 cm the model learned from, runs the model on overlapping
416 px tiles and merges duplicates where tiles overlap. It writes one JSON file per site,
in the format of `samples/SB.GRID.json`.

`samples/SB.GRID.json` is made up for the demo: synthetic detections around the demo
project's coordinates, not output from real imagery.

## NGeo

NGeo's backend runs the same detector as the indicator `solar_kwp`
(`backend/src/waterpoint/solar/`, see the main README). This copy stays here so the
Exchange runs on its own.

## Limits

- **Resolution.** Below about 0.6 m per pixel it does not work: at 10 m (Sentinel-2) a
  whole solar home system is a fraction of one pixel. The exchange refuses coarser images
  instead of reading them as "no panels". For big solar farms at 10 m, existing
  inventories already exist (Kruitwagen et al., Nature 2021; Microsoft's Global
  Renewables Watch).
- **German training data.** Roofs, soil and installations in rural East Africa look
  different. Before trusting the counts, hand-label 50 to 100 arrays in our own images,
  measure precision and recall, and fine-tune on them.
- **Arrays, not single panels.** The dataset ignores groups of fewer than three panels,
  so single-panel solar home systems are below what this detector can find.
- **Capacity is an estimate.** Box area × 0.75 (boxes include gaps and roof) × 0.2 kWp
  per m² of panel. Calibrate both numbers on a few sites with known capacity.
- **Whose panels?** Panels that appear within the radius might belong to someone else.
  The check never credits more than the NGO reports, but it can credit panels the NGO did
  not build. Use a smaller radius in towns.
- **Images from different days** are often a few metres apart. The check allows 1 m of
  slack around each box when it decides whether an array was already there.
