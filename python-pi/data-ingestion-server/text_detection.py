from dataclasses import dataclass
from functools import lru_cache
from math import ceil, floor
from threading import Lock

import easyocr
from easyocr.utils import four_point_transform
import numpy as np
from PIL import Image

Point = tuple[float, float]
Polygon = tuple[Point, Point, Point, Point]
_detection_lock = Lock()


@dataclass
class TextRegion:
    polygon: Polygon

    def crop(self, image: Image.Image) -> Image.Image:
        """Return an owned, perspective-corrected RGB crop."""
        with image.convert("RGB") as rgb:
            tl, tr, br, bl = self.polygon
            if tl[1] == tr[1] and bl[1] == br[1] and tl[0] == bl[0] and tr[0] == br[0]:
                return rgb.crop((floor(tl[0]), floor(tl[1]), ceil(br[0]), ceil(br[1])))
            rect = np.array(self.polygon, dtype=np.float32)
            pixels = four_point_transform(np.array(rgb), rect)
        return Image.fromarray(pixels)


@lru_cache(maxsize=1)
def _load_detector() -> easyocr.Reader:
    return easyocr.Reader(["en"], gpu=False, recognizer=False, verbose=False)


def detect_lines(image: Image.Image) -> list[TextRegion]:
    """Detect grouped text regions in an upright image, in top-to-bottom order."""
    with image.convert("RGB") as rgb:
        pixels = np.array(rgb)
    with _detection_lock:
        horizontal, free = _load_detector().detect(
            pixels, mag_ratio=2, text_threshold=0.8, low_text=0.7,
            link_threshold=0.6, slope_ths=0.3, ycenter_ths=0.8,
            width_ths=2, add_margin=0.05, min_size=5,
        )
    regions: list[TextRegion] = []

    def add_region(points: Polygon) -> None:
        def clip(point: Point) -> Point:
            x, y = point
            return (
                max(0.0, min(x, float(image.width))),
                max(0.0, min(y, float(image.height))),
            )

        clipped: Polygon = (clip(points[0]), clip(points[1]), clip(points[2]), clip(points[3]))
        width = max(x for x, _ in clipped) - min(x for x, _ in clipped)
        height = max(y for _, y in clipped) - min(y for _, y in clipped)
        if width < 2 or height < 2:
            raise ValueError("EasyOCR returned a degenerate text region")
        regions.append(TextRegion(clipped))

    boxes = [list(map(float, box)) for box in horizontal[0]]
    if any(right <= left or bottom <= top for left, right, top, bottom in boxes):
        raise ValueError("EasyOCR returned a degenerate text region")
    grouped: list[list[float]] = []
    for left, right, top, bottom in sorted(boxes, key=lambda box: box[0]):
        height = bottom - top
        candidates = [
            box for box in grouped
            if left >= box[1]
            and left - box[1] <= 2 * max(height, box[3] - box[2])
            and abs((top + bottom - box[2] - box[3]) / 2)
            <= 0.6 * max(height, box[3] - box[2])
            and max(bottom, box[3]) - min(top, box[2])
            <= 1.6 * max(height, box[3] - box[2])
        ]
        if candidates:
            match = min(candidates, key=lambda box: abs((top + bottom - box[2] - box[3]) / 2))
            match[:] = [
                min(left, match[0]), max(right, match[1]),
                min(top, match[2]), max(bottom, match[3]),
            ]
        else:
            grouped.append([left, right, top, bottom])
    for left, right, top, bottom in grouped:
        # High-confidence CRAFT boxes omit some character edges.
        padding = max(2.0, (bottom - top) * 0.15)
        left, right, top, bottom = (
            left - padding, right + padding, top - padding, bottom + padding
        )
        add_region((
            (float(left), float(top)), (float(right), float(top)),
            (float(right), float(bottom)), (float(left), float(bottom)),
        ))
    for points in free[0]:
        add_region((
            (float(points[0][0]), float(points[0][1])),
            (float(points[1][0]), float(points[1][1])),
            (float(points[2][0]), float(points[2][1])),
            (float(points[3][0]), float(points[3][1])),
        ))
    return sorted(
        regions,
        key=lambda region: (
            min(y for _, y in region.polygon), min(x for x, _ in region.polygon)
        ),
    )
