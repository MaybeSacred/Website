from contextlib import ExitStack
from io import BytesIO

from PIL import Image, ImageOps
import pytesseract


def extract_text(
    image: Image.Image,
    *,
    lang: str = "eng",
    config: str = "",
    timeout: int = 30,
    rotation: int = 0,
    scale: int = 1,
) -> str:
    """Return OCR text without modifying or closing the caller's Pillow image."""
    if scale < 1:
        raise ValueError("OCR scale must be a positive integer")
    with ExitStack() as resources:
        prepared = image
        if image.getexif().get(274) in (2, 3, 4, 5, 6, 7, 8):
            prepared = ImageOps.exif_transpose(image)
            resources.callback(prepared.close)
        if rotation:
            prepared = prepared.rotate(rotation, expand=True, fillcolor="white")
            resources.callback(prepared.close)
        if scale != 1:
            prepared = prepared.resize(
                (prepared.width * scale, prepared.height * scale),
                resample=Image.Resampling.LANCZOS,
            )
            resources.callback(prepared.close)
        return pytesseract.image_to_string(
            prepared, lang=lang, config=config, timeout=timeout
        )


def extract_text_from_bytes(
    image_bytes: bytes,
    *,
    lang: str = "eng",
    config: str = "",
    timeout: int = 30,
    rotation: int = 0,
    scale: int = 1,
) -> str:
    """Decode an encoded image in memory and return its first frame's OCR text."""
    with BytesIO(image_bytes) as stream:
        image = Image.open(stream)
        try:
            return extract_text(
                image, lang=lang, config=config, timeout=timeout,
                rotation=rotation, scale=scale,
            )
        finally:
            image.close()
