"""Tiling and box merging for running the detector over a whole image. No dependencies."""

Box = tuple[float, float, float, float, float]  # x0, y0, x1, y1 in pixels, confidence


def tile_windows(
    width: int, height: int, tile: int = 416, overlap: int = 96
) -> list[tuple[int, int, int, int]]:
    """Windows (x0, y0, x1, y1) of at most tile x tile pixels that cover the image.
    Neighbours overlap, so an array cut by one window's edge is whole in the next one."""
    if overlap >= tile:
        raise ValueError("overlap must be smaller than the tile")
    stride = tile - overlap

    def starts(n: int) -> list[int]:
        if n <= tile:
            return [0]
        return sorted({*range(0, n - tile, stride), n - tile})

    return [
        (x, y, min(x + tile, width), min(y + tile, height)) for y in starts(height) for x in starts(width)
    ]


def _inter(a: Box, b: Box) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _area(a: Box) -> float:
    return max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])


def iou(a: Box, b: Box) -> float:
    inter = _inter(a, b)
    union = _area(a) + _area(b) - inter
    return inter / union if union > 0 else 0.0


def ios(a: Box, b: Box) -> float:
    """Intersection over the smaller box: 1.0 when one box lies inside the other."""
    smaller = min(_area(a), _area(b))
    return _inter(a, b) / smaller if smaller > 0 else 0.0


def nms(boxes: list[Box], iou_threshold: float = 0.5, ios_threshold: float = 0.7) -> list[Box]:
    """Merge detections from overlapping windows: keep the most confident box and drop
    boxes that overlap it, including a part of an array that lies inside the whole one."""
    kept: list[Box] = []
    for b in sorted(boxes, key=lambda b: -b[4]):
        if all(iou(b, k) < iou_threshold and ios(b, k) < ios_threshold for k in kept):
            kept.append(b)
    return kept
