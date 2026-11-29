from base64 import b64encode
from contextlib import closing
from dataclasses import dataclass
from io import BytesIO
from math import ceil, floor
import sys

from PIL import Image, ImageOps

from .domain.ocr import ImageSlice, PageResult, SectionResult


class VisionUnavailableError(RuntimeError):
    pass


def encode_image(image: Image.Image) -> ImageSlice:
    with BytesIO() as stream:
        image.save(stream, format="PNG")
        return {
            "media_type": "image/png", "encoding": "base64",
            "data": b64encode(stream.getvalue()).decode("ascii"),
            "width": image.width, "height": image.height,
        }


def extract_page_result_from_bytes(
    image_bytes: bytes, *, rotation: int = 0, detect_regions: bool = False,
) -> PageResult:
    """Return Vision recognition, optionally using EasyOCR crops, with page polygons."""
    if sys.platform != "darwin":
        raise VisionUnavailableError("Apple Vision OCR requires macOS")
    with BytesIO(image_bytes) as stream, Image.open(stream) as image:
        with ImageOps.exif_transpose(image) as normalized, normalized.convert("RGB") as rgb:
            with closing(rgb.rotate(rotation, expand=True, fillcolor="white")) as upright:
                sections: list[SectionResult] = []
                if detect_regions:
                    from .text_detection import detect_lines

                    for region in detect_lines(upright):
                        with closing(region.crop(upright)) as crop:
                            lines = recognize_lines(crop)
                            sections.append({
                                "polygon": [[x, y] for x, y in region.polygon],
                                "text": "\n".join(line.text for line in lines),
                                "image": encode_image(crop),
                            })
                else:
                    for line in recognize_lines(upright):
                        left, top = line.polygon[0]
                        right, bottom = line.polygon[2]
                        with closing(upright.crop((floor(left), floor(top), ceil(right), ceil(bottom)))) as crop:
                            sections.append({
                                "polygon": line.polygon, "text": line.text,
                                "confidence": line.confidence, "image": encode_image(crop),
                            })
                return {
                    "rotation": rotation, "width": upright.width, "height": upright.height,
                    "source_image": encode_image(upright), "sections": sections,
                    "text": "\n".join(section["text"] for section in sections),
                }


@dataclass
class RecognizedLine:
    text: str
    confidence: float
    polygon: list[list[float]]


@dataclass
class RecognizedRegion:
    polygon: list[list[float]]
    width: int
    height: int
    lines: list[RecognizedLine]


def recognize_detected_regions(
    image: Image.Image, *, rotation: int = 0,
) -> list[RecognizedRegion]:
    """EasyOCR page polygons plus Vision lines in each crop's local coordinates."""
    if sys.platform != "darwin":
        raise VisionUnavailableError("Apple Vision OCR requires macOS")
    from .text_detection import detect_lines

    regions: list[RecognizedRegion] = []
    with ImageOps.exif_transpose(image) as normalized, normalized.convert("RGB") as rgb:
        with rgb.rotate(rotation, expand=True, fillcolor="white") as upright:
            for region in detect_lines(upright):
                crop = region.crop(upright)
                try:
                    regions.append(RecognizedRegion(
                        polygon=[[x, y] for x, y in region.polygon],
                        width=crop.width, height=crop.height,
                        lines=recognize_lines(crop),
                    ))
                finally:
                    crop.close()
    return regions


def recognize_lines(image: Image.Image, *, rotation: int = 0) -> list[RecognizedLine]:
    """Run local macOS Vision OCR; polygons use upright image pixel coordinates."""
    if sys.platform != "darwin":
        raise VisionUnavailableError("Apple Vision OCR requires macOS")
    try:
        import Foundation
        import Vision
    except ImportError as error:
        raise VisionUnavailableError("Apple Vision OCR requires the optional vision dependencies") from error

    with ImageOps.exif_transpose(image) as normalized, normalized.convert("RGB") as rgb:
        with rgb.rotate(rotation, expand=True, fillcolor="white") as upright:
            width, height = upright.size
            with BytesIO() as stream:
                upright.save(stream, format="PNG")
                data = getattr(Foundation, "NSData").dataWithBytes_length_(
                    stream.getvalue(), stream.tell()
                )
    request = getattr(Vision, "VNRecognizeTextRequest").alloc().init()
    request.setRecognitionLevel_(getattr(Vision, "VNRequestTextRecognitionLevelAccurate"))
    request.setUsesLanguageCorrection_(True)
    request.setRecognitionLanguages_(["en-US"])
    handler = getattr(Vision, "VNImageRequestHandler").alloc().initWithData_options_(data, {})
    success, error = handler.performRequests_error_([request], None)
    if not success:
        raise RuntimeError(f"Apple Vision OCR failed: {error}")
    lines: list[RecognizedLine] = []
    for observation in request.results():
        candidates = observation.topCandidates_(1)
        if not candidates:
            raise RuntimeError("Apple Vision returned a text observation without a candidate")
        candidate = candidates[0]
        box = observation.boundingBox()
        left = max(0.0, min(float(box.origin.x) * width, float(width)))
        right = max(0.0, min(float(box.origin.x + box.size.width) * width, float(width)))
        bottom = max(0.0, min((1 - float(box.origin.y)) * height, float(height)))
        top = max(0.0, min((1 - float(box.origin.y + box.size.height)) * height, float(height)))
        lines.append(RecognizedLine(
            text=str(candidate.string()), confidence=float(candidate.confidence()),
            polygon=[[left, top], [right, top], [right, bottom], [left, bottom]],
        ))
    return sorted(lines, key=lambda line: (line.polygon[0][1], line.polygon[0][0]))


def recognize_lines_from_bytes(
    image_bytes: bytes, *, rotation: int = 0,
) -> list[RecognizedLine]:
    with BytesIO(image_bytes) as stream:
        image = Image.open(stream)
        try:
            return recognize_lines(image, rotation=rotation)
        finally:
            image.close()


def extract_text_from_bytes(image_bytes: bytes, *, rotation: int = 0) -> str:
    return "\n".join(
        line.text for line in recognize_lines_from_bytes(image_bytes, rotation=rotation)
    )
