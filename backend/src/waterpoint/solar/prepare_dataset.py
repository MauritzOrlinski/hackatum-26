"""Turn the published solar panel dataset into a YOLO training set. No dependencies.

The dataset (Clark & Pacifici, Scientific Data 10:636, 2023) comes in two parts:
  * labels: figshare, https://doi.org/10.6084/m9.figshare.22081091 (text files)
  * images: Maxar, after registering (TIF chips, CC BY-NC 4.0)

Both are named like solarpanels_hd_1__x0_0_y0_14027_dxdy_832: image type (native 31 cm
chips of 416 px, or HD 15.5 cm chips of 832 px), tile, position in the tile, chip size.
A label row is "category x_center y_center width height", normalised to the chip. The
category is how sure the annotator was: 0 high (confirmed in Google Earth), 1 moderate,
2 low (could be a glass roof).

    uv run python -m waterpoint.solar.prepare_dataset --labels labels/ --images chips/ \\
        --out ../data/solar-dataset

Every chip is centred on one array, so neighbouring chips overlap a lot. A random split
would put nearly the same picture into training and validation, so a whole tile is held
out instead (tile 3 by default).
"""

import argparse
import json
import os
import re
import shutil
import sys
from collections.abc import Iterable

NAME = re.compile(
    r"^solarpanels_(?P<res>[a-z]+)_(?P<tile>\d+)__x0_(?P<x>\d+)_y0_(?P<y>\d+)_dxdy_(?P<size>\d+)$"
)
IMAGE_EXT = (".tif", ".tiff", ".png", ".jpg", ".jpeg")
CONFIDENCE = {"high": 0, "moderate": 1, "low": 2}


def parse_name(stem: str) -> dict[str, str] | None:
    m = NAME.match(stem)
    return m.groupdict() if m else None


def convert_labels(text: str, max_category: int) -> tuple[list[str], int]:
    """Rows up to max_category become class 0 ("solar"); returns (rows, number dropped)."""
    rows, dropped = [], 0
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if len(parts) != 5:
            raise ValueError(f"expected 'category x y w h', got {line!r}")
        if int(float(parts[0])) > max_category:
            dropped += 1
            continue
        x, y, w, h = (float(v) for v in parts[1:])
        rows.append(f"0 {x:.6f} {y:.6f} {w:.6f} {h:.6f}")
    return rows, dropped


def _files(folder: str, extensions: Iterable[str]) -> dict[str, str]:
    out = {}
    for dirpath, _, names in os.walk(folder):
        for name in names:
            stem, ext = os.path.splitext(name)
            if ext.lower() in extensions:
                out[stem] = os.path.join(dirpath, name)
    return out


def prepare(
    labels_dir: str,
    images_dir: str,
    out_dir: str,
    resolution: str = "native",
    val_tiles: Iterable[int] = (3,),
    min_confidence: str = "moderate",
    link: bool = False,
) -> dict:
    max_category = CONFIDENCE[min_confidence]
    val_tiles = set(val_tiles)
    labels = _files(labels_dir, (".txt",))
    images = _files(images_dir, IMAGE_EXT)
    counts = {"train": 0, "val": 0, "boxes": 0, "dropped": 0, "no_image": 0, "resolutions": set()}
    for split in ("train", "val"):
        os.makedirs(os.path.join(out_dir, "images", split), exist_ok=True)
        os.makedirs(os.path.join(out_dir, "labels", split), exist_ok=True)

    for stem in sorted(labels):
        info = parse_name(stem)
        if not info:
            continue
        counts["resolutions"].add(info["res"])
        if info["res"] != resolution:
            continue
        if stem not in images:
            counts["no_image"] += 1
            continue
        with open(labels[stem], encoding="utf-8") as fh:
            rows, dropped = convert_labels(fh.read(), max_category)
        split = "val" if int(info["tile"]) in val_tiles else "train"
        src = images[stem]
        dst = os.path.join(out_dir, "images", split, os.path.basename(src))
        if os.path.lexists(dst):
            os.remove(dst)
        if link:
            os.symlink(os.path.abspath(src), dst)
        else:
            shutil.copy2(src, dst)
        with open(os.path.join(out_dir, "labels", split, stem + ".txt"), "w", encoding="utf-8") as fh:
            fh.write("".join(row + "\n" for row in rows))
        counts[split] += 1
        counts["boxes"] += len(rows)
        counts["dropped"] += dropped

    with open(os.path.join(out_dir, "data.yaml"), "w", encoding="utf-8") as fh:
        fh.write(
            "# Solar panels in satellite imagery (Clark & Pacifici 2023), from waterpoint.solar.prepare_dataset\n"
            f"path: {json.dumps(os.path.abspath(out_dir))}\n"
            "train: images/train\nval: images/val\nnames:\n  0: solar\n"
        )
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--labels", required=True, help="folder with the figshare label files")
    parser.add_argument("--images", required=True, help="folder with the Maxar image chips")
    parser.add_argument("--out", required=True, help="output folder for the YOLO dataset")
    parser.add_argument("--resolution", default="native", help="image type in the file names: native or hd")
    parser.add_argument(
        "--val-tile", type=int, action="append", help="tile held out for validation (default 3)"
    )
    parser.add_argument("--min-confidence", choices=list(CONFIDENCE), default="moderate",
                        help="lowest annotator confidence to keep (default moderate: drops possible glass roofs)")  # fmt: skip
    parser.add_argument("--link", action="store_true", help="symlink the images instead of copying them")
    args = parser.parse_args(argv)

    counts = prepare(args.labels, args.images, args.out, args.resolution, args.val_tile or [3],
                     args.min_confidence, args.link)  # fmt: skip
    if not counts["train"] and not counts["val"]:
        found = ", ".join(sorted(counts["resolutions"])) or "none"
        print(f"No chips found for resolution {args.resolution!r} with matching images "
              f"(image types in the label names: {found}).", file=sys.stderr)  # fmt: skip
        return 1
    print(f"{counts['train']} training and {counts['val']} validation chips, {counts['boxes']} boxes "
          f"({counts['dropped']} below {args.min_confidence} confidence left out).")  # fmt: skip
    if counts["no_image"]:
        print(f"{counts['no_image']} label files had no image and were skipped.", file=sys.stderr)
    print(f"Dataset: {os.path.join(args.out, 'data.yaml')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
