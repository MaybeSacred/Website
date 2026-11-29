import importlib
from io import BytesIO
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError
import pytesseract

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
ocr = importlib.import_module("python-pi.data-ingestion-server.ocr")


class OcrTests(unittest.TestCase):
    def test_exif_orientation_is_applied_before_manual_rotation(self):
        with Image.new("RGB", (20, 10), "white") as image:
            image.getexif()[274] = 6

            def recognize(prepared, **options):
                self.assertEqual(prepared.size, (10, 20))
                self.assertNotIn(274, prepared.getexif())
                return "Text"

            with patch.object(ocr.pytesseract, "image_to_string", side_effect=recognize):
                self.assertEqual(ocr.extract_text(image, rotation=180), "Text")
            self.assertEqual(image.size, (20, 10))
            self.assertEqual(image.getexif()[274], 6)

    def test_pillow_image_and_options_are_forwarded_without_altering_text(self):
        with Image.new("RGB", (20, 20), "white") as image:
            with patch.object(
                ocr.pytesseract, "image_to_string", return_value="Hello\n\n"
            ) as recognize:
                self.assertEqual(
                    ocr.extract_text(image, lang="fra", config="--psm 6", timeout=2),
                    "Hello\n\n",
                )
                recognize.assert_called_once_with(
                    image, lang="fra", config="--psm 6", timeout=2
                )
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))

    def test_encoded_images_are_decoded_in_memory(self):
        for format, mode in (("PNG", "RGBA"), ("JPEG", "RGB"), ("TIFF", "L")):
            with self.subTest(format=format):
                with BytesIO() as stream, Image.new(mode, (20, 10), "white") as image:
                    image.save(stream, format=format)
                    payload = stream.getvalue()

                def recognize(decoded, **options):
                    self.assertIsInstance(decoded, Image.Image)
                    self.assertEqual(decoded.size, (20, 10))
                    self.assertEqual(decoded.mode, mode)
                    decoded.load()
                    self.assertEqual(options, {
                        "lang": "eng", "config": "", "timeout": 30,
                    })
                    return "Example\n"

                with patch.object(
                    ocr.pytesseract, "image_to_string", side_effect=recognize
                ):
                    self.assertEqual(ocr.extract_text_from_bytes(payload), "Example\n")

    def test_bytes_helper_forwards_custom_options_and_closes_decoded_image(self):
        with BytesIO() as stream, Image.new("RGB", (20, 20)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(ocr, "extract_text", return_value="Bonjour") as recognize:
            self.assertEqual(
                ocr.extract_text_from_bytes(
                    payload, lang="fra", config="--psm 7", timeout=5
                ),
                "Bonjour",
            )
            recognize.assert_called_once()
            self.assertEqual(recognize.call_args.kwargs, {
                "lang": "fra", "config": "--psm 7", "timeout": 5,
                "rotation": 0, "scale": 1,
            })
            decoded = recognize.call_args.args[0]
        with self.assertRaises(ValueError):
            decoded.load()

    def test_invalid_images_raise_without_calling_tesseract(self):
        for payload in (b"", b"not an image", b"\x89PNG\r\n\x1a\n"):
            with self.subTest(payload=payload):
                with patch.object(ocr.pytesseract, "image_to_string") as recognize:
                    with self.assertRaises(UnidentifiedImageError):
                        ocr.extract_text_from_bytes(payload)
                    recognize.assert_not_called()

    def test_blank_image_text_is_not_replaced(self):
        with Image.new("RGB", (20, 20)) as image:
            with patch.object(ocr.pytesseract, "image_to_string", return_value=""):
                self.assertEqual(ocr.extract_text(image), "")

    def test_rotation_and_scaling_preserve_caller_image_and_close_copy(self):
        with Image.new("RGB", (20, 10), "white") as image:
            def recognize(prepared, **options):
                self.assertEqual(prepared.size, (30, 60))
                self.assertEqual(options["config"], "--psm 6")
                return "Text"

            with patch.object(
                ocr.pytesseract, "image_to_string", side_effect=recognize
            ) as scan:
                self.assertEqual(
                    ocr.extract_text(image, rotation=-90, scale=3, config="--psm 6"),
                    "Text",
                )
                prepared = scan.call_args.args[0]
            self.assertEqual(image.size, (20, 10))
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
            with self.assertRaises(ValueError):
                prepared.load()

    def test_bytes_helper_forwards_preprocessing_options(self):
        with BytesIO() as stream, Image.new("RGB", (20, 10)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(ocr, "extract_text", return_value="Text") as scan:
            ocr.extract_text_from_bytes(payload, rotation=-90, scale=2, config="--psm 6")
            self.assertEqual(scan.call_args.kwargs, {
                "lang": "eng", "config": "--psm 6", "timeout": 30,
                "rotation": -90, "scale": 2,
            })

    def test_invalid_scale_raises_before_ocr(self):
        with Image.new("RGB", (20, 10)) as image:
            for scale in (0, -1):
                with patch.object(ocr.pytesseract, "image_to_string") as scan:
                    with self.assertRaisesRegex(ValueError, "positive integer"):
                        ocr.extract_text(image, scale=scale)
                    scan.assert_not_called()

    def test_ocr_errors_propagate_and_owned_image_is_closed(self):
        with BytesIO() as stream, Image.new("RGB", (20, 20)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        for error in (
            pytesseract.TesseractNotFoundError(),
            pytesseract.TesseractError(1, "Missing language data"),
            RuntimeError("Tesseract process timeout"),
        ):
            with self.subTest(error=type(error).__name__):
                with patch.object(
                    ocr.pytesseract, "image_to_string", side_effect=error
                ) as recognize:
                    with self.assertRaises(type(error)) as raised:
                        ocr.extract_text_from_bytes(payload)
                    self.assertIs(raised.exception, error)
                    decoded = recognize.call_args.args[0]
                with self.assertRaises(ValueError):
                    decoded.load()


@unittest.skipUnless(shutil.which("tesseract"), "Tesseract executable is not installed")
class TesseractIntegrationTests(unittest.TestCase):
    def test_sideways_printed_text_can_be_rotated_and_scaled_in_memory(self):
        with Image.new("RGB", (600, 100), "white") as image:
            ImageDraw.Draw(image).text(
                (20, 20), "Georgia rattlesnake",
                font=ImageFont.load_default(size=40), fill="black",
            )
            with image.rotate(90, expand=True) as sideways, BytesIO() as stream:
                sideways.save(stream, format="PNG")
                self.assertEqual(
                    ocr.extract_text_from_bytes(
                        stream.getvalue(), rotation=-90, scale=2, config="--psm 6"
                    ).strip(),
                    "Georgia rattlesnake",
                )

    @unittest.expectedFailure
    def test_handwritten_inventory_first_line_reads_georgia_rattlesnake(self):
        fixture = Path(__file__).parent / "fixtures" / "handwritten_seed_inventory.png"
        with Image.open(fixture) as photo, photo.rotate(-90, expand=True) as upright:
            with upright.crop((60, 30, 360, 305)) as first_column:
                text = ocr.extract_text(
                    first_column, scale=2, config="--oem 3 --psm 6"
                )
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
        self.assertEqual(first_line.casefold(), "georgia rattlesnake")

    def test_generated_image_and_encoded_bytes_return_actual_text(self):
        with Image.new("RGB", (500, 100), "white") as image:
            ImageDraw.Draw(image).text(
                (20, 20), "HELLO OCR 123",
                font=ImageFont.load_default(size=40), fill="black",
            )
            self.assertEqual(
                ocr.extract_text(image, config="--psm 7").strip(), "HELLO OCR 123"
            )
            with BytesIO() as stream:
                image.save(stream, format="PNG")
                self.assertEqual(
                    ocr.extract_text_from_bytes(
                        stream.getvalue(), config="--psm 7"
                    ).strip(),
                    "HELLO OCR 123",
                )


if __name__ == "__main__":
    unittest.main()
