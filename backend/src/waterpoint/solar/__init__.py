"""Solar panel detection for the solar check (indicator `solar_kwp`, see providers/solar.py).

check.py            arrays -> capacity, new arrays since a baseline image, verdict against a report
geo.py              tiling and box merging for the detector (no dependencies)
detect.py           find solar arrays in a very-high-resolution GeoTIFF (needs ultralytics)
prepare_dataset.py  the published solar panel labels -> a YOLO training set
train.py            fine-tune YOLOv8n on that set (needs ultralytics)
"""
