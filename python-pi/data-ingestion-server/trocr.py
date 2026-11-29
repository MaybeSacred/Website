from base64 import b64encode
from functools import lru_cache
from io import BytesIO
import json
from threading import Lock

from PIL import Image, ImageOps
import torch
from transformers import TrOCRProcessor, ViTImageProcessor, VisionEncoderDecoderModel

from .text_detection import detect_lines
from .domain.ocr import PageResult, SectionResult

MODEL_ID = "microsoft/trocr-base-handwritten"
_inference_lock = Lock()


@lru_cache(maxsize=1)
def _load_model() -> tuple[TrOCRProcessor, VisionEncoderDecoderModel]:
    processor = TrOCRProcessor.from_pretrained(MODEL_ID, use_fast=False)
    model = VisionEncoderDecoderModel.from_pretrained(MODEL_ID)
    if not isinstance(model, VisionEncoderDecoderModel):
        raise TypeError("TrOCR requires a VisionEncoderDecoderModel")
    model.eval()
    return processor, model


def extract_text(
    image: Image.Image,
    *,
    rotation: int = 0,
    crop: tuple[int, int, int, int] | None = None,
) -> str:
    """Recognize one handwritten line; crop coordinates refer to the rotated image."""
    with ImageOps.exif_transpose(image) as normalized, normalized.convert("RGB") as rgb:
        with rgb.rotate(rotation, expand=True, fillcolor="white") as upright:
            if crop is not None:
                left, top, right, bottom = crop
                if not (0 <= left < right <= upright.width and 0 <= top < bottom <= upright.height):
                    raise ValueError("TrOCR crop must be a nonempty region inside the image")
            with upright.crop(crop or (0, 0, upright.width, upright.height)) as line:
                with _inference_lock, torch.inference_mode():
                    processor, model = _load_model()
                    image_processor = getattr(processor, "image_processor")
                    if not isinstance(image_processor, ViTImageProcessor):
                        raise TypeError("TrOCR requires a ViTImageProcessor")
                    pixel_values = image_processor(
                        images=line, return_tensors="pt"
                    ).pixel_values
                    generated_ids = model.generate(pixel_values, max_new_tokens=128)
                    return processor.batch_decode(
                        generated_ids, skip_special_tokens=True
                    )[0]


def extract_text_from_bytes(
    image_bytes: bytes,
    *,
    rotation: int = 0,
    crop: tuple[int, int, int, int] | None = None,
) -> str:
    with BytesIO(image_bytes) as stream:
        image = Image.open(stream)
        try:
            return extract_text(image, rotation=rotation, crop=crop)
        finally:
            image.close()


def extract_page_text(image: Image.Image, *, rotation: int = 0) -> str:
    """Detect line regions with EasyOCR and recognize each with TrOCR."""
    return _extract_page(image, rotation=rotation, include_images=False)["text"]


def _extract_page(
    image: Image.Image, *, rotation: int, include_images: bool,
) -> PageResult:
    with ImageOps.exif_transpose(image) as normalized, normalized.convert("RGB") as rgb:
        with rgb.rotate(rotation, expand=True, fillcolor="white") as upright:
            lines: list[str] = []
            sections: list[SectionResult] = []
            for region in detect_lines(upright):
                line = region.crop(upright)
                try:
                    text = extract_text(line)
                    lines.append(text)
                    if include_images:
                        with BytesIO() as stream:
                            line.save(stream, format="PNG")
                            data = b64encode(stream.getvalue()).decode("ascii")
                        sections.append({
                            "polygon": [[x, y] for x, y in region.polygon],
                            "image": {
                                "media_type": "image/png", "encoding": "base64",
                                "data": data, "width": line.width, "height": line.height,
                            },
                            "text": text,
                        })
                finally:
                    line.close()
            result: PageResult = {
                "rotation": rotation, "width": upright.width, "height": upright.height,
                "sections": sections, "text": "\n".join(lines),
            }
            if include_images:
                with BytesIO() as stream:
                    upright.save(stream, format="PNG")
                    result["source_image"] = {
                        "media_type": "image/png", "encoding": "base64",
                        "data": b64encode(stream.getvalue()).decode("ascii"),
                        "width": upright.width, "height": upright.height,
                    }
            return result


def extract_page_json(image: Image.Image, *, rotation: int = 0) -> str:
    """Return JSON with upright polygons, actual PNG crops, and recognized text."""
    return json.dumps(_extract_page(image, rotation=rotation, include_images=True))


def extract_page_result_from_bytes(image_bytes: bytes, *, rotation: int = 0) -> PageResult:
    with BytesIO(image_bytes) as stream:
        image = Image.open(stream)
        try:
            return _extract_page(image, rotation=rotation, include_images=True)
        finally:
            image.close()


def extract_page_json_from_bytes(image_bytes: bytes, *, rotation: int = 0) -> str:
    return json.dumps(extract_page_result_from_bytes(image_bytes, rotation=rotation))


def extract_page_text_from_bytes(image_bytes: bytes, *, rotation: int = 0) -> str:
    with BytesIO(image_bytes) as stream:
        image = Image.open(stream)
        try:
            return extract_page_text(image, rotation=rotation)
        finally:
            image.close()
