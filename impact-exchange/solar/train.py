#!/usr/bin/env python3
"""Fine-tune a small YOLO model to find solar arrays.

    pip install -r solar/requirements.txt
    python3 solar/prepare_dataset.py --labels labels/ --images chips/ --out datasets/solar
    python3 solar/train.py --data datasets/solar/data.yaml

Needs a GPU to be quick: on a free Colab T4 we expect well under an hour for the
defaults (a rough estimate). The best weights end up in runs/detect/<name>/weights/best.pt.
"""
from __future__ import annotations

import argparse


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", required=True, help="data.yaml from prepare_dataset.py")
    parser.add_argument("--model", default="yolov8n.pt", help="starting weights (ultralytics downloads them)")
    parser.add_argument("--imgsz", type=int, default=832,
                        help="chips are 416 px; training at twice the size helps with small rooftop arrays")
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--name", default="solar")
    args = parser.parse_args(argv)

    from ultralytics import YOLO

    model = YOLO(args.model)
    # Satellite images are taken from above, so upside-down is as valid as mirrored.
    model.train(data=args.data, imgsz=args.imgsz, epochs=args.epochs, batch=args.batch, name=args.name,
                fliplr=0.5, flipud=0.5, patience=20)
    metrics = model.val(data=args.data, imgsz=args.imgsz)
    print(f"Held-out tile: mAP50 {metrics.box.map50:.3f}, mAP50-95 {metrics.box.map:.3f}")
    print(f"Weights: {model.trainer.best}")


if __name__ == "__main__":
    main()
