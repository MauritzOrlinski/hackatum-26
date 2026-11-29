"""Fine-tune a small YOLO model to find solar arrays, and save it where the provider looks.

    uv run python -m waterpoint.solar.prepare_dataset --labels ... --images ... --out ../data/solar-dataset
    uv run --with ultralytics python -m waterpoint.solar.train --data ../data/solar-dataset/data.yaml

Needs a GPU to be quick: on a free Colab T4 we expect well under an hour for the
defaults (a rough estimate). The best weights are copied to SOLAR_WEIGHTS
(data/models/solar.pt unless set in .env).
"""

import argparse
import shutil
from pathlib import Path

from waterpoint import config


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--data", required=True, help="data.yaml from prepare_dataset")
    parser.add_argument("--model", default="yolov8n.pt", help="starting weights (ultralytics downloads them)")
    parser.add_argument("--imgsz", type=int, default=832,
                        help="chips are 416 px; training at twice the size helps with small rooftop arrays")  # fmt: skip
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument(
        "--out", type=Path, default=config.SOLAR_WEIGHTS, help="where to copy the best weights"
    )
    args = parser.parse_args(argv)

    from ultralytics import YOLO

    model = YOLO(args.model)
    # Satellite images are taken from above, so upside-down is as valid as mirrored.
    model.train(data=args.data, imgsz=args.imgsz, epochs=args.epochs, batch=args.batch, name="solar",
                fliplr=0.5, flipud=0.5, patience=20)  # fmt: skip
    metrics = model.val(data=args.data, imgsz=args.imgsz)
    print(f"held-out tile: mAP50 {metrics.box.map50:.3f}, mAP50-95 {metrics.box.map:.3f}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(model.trainer.best, args.out)
    print(f"weights: {args.out}")


if __name__ == "__main__":
    main()
