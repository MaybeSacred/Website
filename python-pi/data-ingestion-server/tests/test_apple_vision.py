from difflib import SequenceMatcher
import importlib
import importlib.util
from io import BytesIO
import json
from math import ceil, floor
import os
from pathlib import Path
import re
import sys
from time import perf_counter
import unittest
from unittest.mock import patch

from PIL import Image, ImageOps, UnidentifiedImageError

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
vision = importlib.import_module("python-pi.data-ingestion-server.apple_vision")
FIXTURES = Path(__file__).parent / "fixtures"
TARGET_LINES = [
    ("Georgia Rattlesnake", 175, 53),
    ("Golden Midget", 150, 76),
    ("Homs Landrace", 150, 93),
    ("Cali poppy", 470, 25),
    ("Caraway", 460, 46),
    ("Catnip", 460, 65),
]


class AppleVisionTests(unittest.TestCase):
    def test_easyocr_page_result_preserves_page_polygons_exact_crops_and_empty_regions(self):
        detection = importlib.import_module("python-pi.data-ingestion-server.text_detection")
        regions = [
            detection.TextRegion(((1, 2), (7, 2), (7, 8), (1, 8))),
            detection.TextRegion(((1, 10), (7, 10), (7, 16), (1, 16))),
        ]
        with BytesIO() as stream, Image.new("RGB", (20, 10), "red") as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with (
            patch.object(vision.sys, "platform", "darwin"),
            patch.object(detection, "detect_lines", return_value=regions) as detect,
            patch.object(vision, "recognize_lines", side_effect=[
                [vision.RecognizedLine("First", 0.9, []),
                 vision.RecognizedLine("Second", 0.8, [])], [],
            ]) as scan,
        ):
            result = vision.extract_page_result_from_bytes(payload, rotation=-90, detect_regions=True)
        self.assertEqual((result["width"], result["height"]), (10, 20))
        self.assertEqual(result["text"], "First\nSecond\n")
        self.assertEqual([section["text"] for section in result["sections"]], ["First\nSecond", ""])
        with Image.open(BytesIO(b64decode(result["source_image"]["data"]))) as source:
            for section, region in zip(result["sections"], regions):
                self.assertEqual(section["polygon"], [list(point) for point in region.polygon])
                with (
                    region.crop(source) as expected,
                    Image.open(BytesIO(b64decode(section["image"]["data"]))) as crop,
                ):
                    self.assertEqual(crop.tobytes(), expected.tobytes())
        detect.assert_called_once()
        for call in scan.call_args_list:
            with self.assertRaises(ValueError):
                call.args[0].load()

    def test_easyocr_page_result_empty_page_and_recognition_failure(self):
        detection = importlib.import_module("python-pi.data-ingestion-server.text_detection")
        with BytesIO() as stream, Image.new("RGB", (10, 10)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with (
            patch.object(vision.sys, "platform", "darwin"),
            patch.object(detection, "detect_lines", return_value=[]) as detect,
            patch.object(vision, "recognize_lines", side_effect=RuntimeError("OCR failed")) as scan,
        ):
            result = vision.extract_page_result_from_bytes(payload, detect_regions=True)
            self.assertEqual(result["sections"], [])
            self.assertEqual(result["text"], "")
            scan.assert_not_called()
            detect.return_value = [detection.TextRegion(((0, 0), (5, 0), (5, 5), (0, 5)))]
            with self.assertRaisesRegex(RuntimeError, "OCR failed"):
                vision.extract_page_result_from_bytes(payload, detect_regions=True)
            with self.assertRaises(ValueError):
                scan.call_args.args[0].load()

    def test_page_result_contains_exact_source_and_line_crops(self):
        with BytesIO() as stream, Image.new("RGB", (20, 10), "red") as image:
            image.getexif()[274] = 6
            image.save(stream, format="PNG", exif=image.getexif())
            payload = stream.getvalue()
        line = vision.RecognizedLine("First", 0.9, [[1.2, 2.3], [6.8, 2.3], [6.8, 7.9], [1.2, 7.9]])
        with (
            patch.object(vision.sys, "platform", "darwin"),
            patch.object(vision, "recognize_lines", return_value=[line]) as scan,
        ):
            result = vision.extract_page_result_from_bytes(payload, rotation=180)
        self.assertEqual((result["width"], result["height"]), (10, 20))
        self.assertEqual(result["rotation"], 180)
        self.assertEqual(result["text"], "First")
        section = result["sections"][0]
        self.assertEqual(section["polygon"], line.polygon)
        self.assertEqual(section["confidence"], 0.9)
        with (
            Image.open(BytesIO(b64decode(result["source_image"]["data"]))) as source,
            Image.open(BytesIO(b64decode(section["image"]["data"]))) as crop,
            source.crop((1, 2, 7, 8)) as expected,
        ):
            self.assertEqual(crop.size, (6, 6))
            self.assertEqual(crop.tobytes(), expected.tobytes())
            self.assertNotIn(274, source.getexif())
        with self.assertRaises(ValueError):
            scan.call_args.args[0].load()

    def test_non_macos_is_explicitly_unsupported(self):
        with Image.new("RGB", (20, 10)) as image:
            with patch.object(vision.sys, "platform", "linux"):
                with self.assertRaisesRegex(RuntimeError, "requires macOS"):
                    vision.recognize_lines(image)

    def test_bytes_helper_forwards_rotation_and_closes_owned_image(self):
        with BytesIO() as stream, Image.new("RGB", (20, 10)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(vision, "recognize_lines", return_value=[]) as recognize:
            self.assertEqual(vision.recognize_lines_from_bytes(payload, rotation=-90), [])
            self.assertEqual(recognize.call_args.kwargs, {"rotation": -90})
            decoded = recognize.call_args.args[0]
        with self.assertRaises(ValueError):
            decoded.load()

    def test_text_helper_preserves_line_output_and_order(self):
        lines = [
            vision.RecognizedLine("First", 0.9, []),
            vision.RecognizedLine("Second .", 0.8, []),
        ]
        with patch.object(vision, "recognize_lines_from_bytes", return_value=lines):
            self.assertEqual(vision.extract_text_from_bytes(b"image"), "First\nSecond .")

    def test_invalid_input_is_not_silently_ignored(self):
        with self.assertRaises(UnidentifiedImageError):
            vision.recognize_lines_from_bytes(b"not an image")

    def test_detected_regions_use_upright_crops_and_preserve_multiple_lines(self):
        detection = importlib.import_module("python-pi.data-ingestion-server.text_detection")
        region = detection.TextRegion(((0, 0), (5, 0), (5, 5), (0, 5)))
        lines = [vision.RecognizedLine("First", 0.9, []),
                 vision.RecognizedLine("Second", 0.8, [])]
        with Image.new("RGB", (20, 10), "red") as image:
            image.putpixel((0, 0), (0, 255, 0))
            image.getexif()[274] = 6
            with ImageOps.exif_transpose(image) as normalized:
                with normalized.rotate(180, expand=True) as upright:
                    with region.crop(upright) as expected:
                        expected_pixels = expected.tobytes()

            def detect(upright):
                self.assertEqual(upright.size, (10, 20))
                self.assertNotIn(274, upright.getexif())
                return [region]

            def recognize(crop):
                self.assertEqual(crop.tobytes(), expected_pixels)
                return lines

            with (
                patch.object(vision.sys, "platform", "darwin"),
                patch.object(detection, "detect_lines", side_effect=detect),
                patch.object(vision, "recognize_lines", side_effect=recognize) as scan,
            ):
                results = vision.recognize_detected_regions(image, rotation=180)
            self.assertEqual(results, [vision.RecognizedRegion(
                [[0, 0], [5, 0], [5, 5], [0, 5]], 5, 5, lines,
            )])
            self.assertEqual(image.size, (20, 10))
            self.assertEqual(image.getexif()[274], 6)
            with self.assertRaises(ValueError):
                scan.call_args.args[0].load()

    def test_detected_regions_empty_page_and_errors(self):
        detection = importlib.import_module("python-pi.data-ingestion-server.text_detection")
        region = detection.TextRegion(((0, 0), (5, 0), (5, 5), (0, 5)))
        with Image.new("RGB", (20, 10)) as image:
            with (
                patch.object(vision.sys, "platform", "darwin"),
                patch.object(detection, "detect_lines", return_value=[]),
                patch.object(vision, "recognize_lines") as scan,
            ):
                self.assertEqual(vision.recognize_detected_regions(image), [])
                scan.assert_not_called()
            with (
                patch.object(vision.sys, "platform", "darwin"),
                patch.object(detection, "detect_lines", side_effect=OSError("Detection failed")),
            ):
                with self.assertRaisesRegex(OSError, "Detection failed"):
                    vision.recognize_detected_regions(image)
            with (
                patch.object(vision.sys, "platform", "darwin"),
                patch.object(detection, "detect_lines", return_value=[region]),
                patch.object(vision, "recognize_lines", side_effect=RuntimeError("OCR failed")) as scan,
            ):
                with self.assertRaisesRegex(RuntimeError, "OCR failed"):
                    vision.recognize_detected_regions(image)
                with self.assertRaises(ValueError):
                    scan.call_args.args[0].load()
            with patch.object(vision.sys, "platform", "linux"):
                with self.assertRaisesRegex(RuntimeError, "requires macOS"):
                    vision.recognize_detected_regions(image)


@unittest.skipUnless(
    sys.platform == "darwin"
    and importlib.util.find_spec("Vision") is not None
    and os.getenv("RUN_VISION_INTEGRATION") == "1",
    "Requires macOS, optional Vision dependencies, and RUN_VISION_INTEGRATION=1",
)
class OriginalImageVisionTests(unittest.TestCase):
    def test_original_easyocr_apple_preview_returns_crops_and_output(self):
        result = vision.extract_page_result_from_bytes(
            (FIXTURES / "handwritten_seed_inventory.png").read_bytes(),
            rotation=-90, detect_regions=True,
        )
        self.assertGreater(len(result["sections"]), 20)
        self.assertEqual(result["text"], "\n".join(section["text"] for section in result["sections"]))
        detection = importlib.import_module("python-pi.data-ingestion-server.text_detection")
        with Image.open(BytesIO(b64decode(result["source_image"]["data"]))) as source:
            self.assertEqual(source.size, (768, 1024))
            regions = detection.detect_lines(source)
            self.assertEqual(len(regions), len(result["sections"]))
            for region, section in zip(regions, result["sections"]):
                self.assertEqual(section["polygon"], [list(point) for point in region.polygon])
                with (
                    region.crop(source) as expected,
                    Image.open(BytesIO(b64decode(section["image"]["data"]))) as crop,
                ):
                    self.assertEqual(crop.tobytes(), expected.tobytes())

    def test_compare_whole_page_with_easyocr_crops(self):
        with Image.open(FIXTURES / "handwritten_seed_inventory.png") as image:
            started = perf_counter()
            whole = vision.recognize_lines(image, rotation=-90)
            whole_seconds = perf_counter() - started
            started = perf_counter()
            regions = vision.recognize_detected_regions(image, rotation=-90)
            cropped_seconds = perf_counter() - started
        self.assertGreater(len(whole), 20)
        self.assertGreater(len(regions), 20)
        for region in regions:
            self.assertGreater(region.width, 1)
            self.assertGreater(region.height, 1)
            for line in region.lines:
                for x, y in line.polygon:
                    self.assertTrue(0 <= x <= region.width)
                    self.assertTrue(0 <= y <= region.height)

        def score(target, text):
            normalize = lambda value: re.sub(r"[^a-z0-9]", "", value.casefold())
            return SequenceMatcher(None, normalize(target), normalize(text)).ratio()

        rows = []
        matched_regions = []
        for target, x, y in TARGET_LINES:
            matches = [
                region for region in regions
                if min(px for px, _ in region.polygon) <= x <= max(px for px, _ in region.polygon)
                and min(py for _, py in region.polygon) <= y <= max(py for _, py in region.polygon)
            ]
            self.assertEqual(len(matches), 1, target)
            matched_regions.append(matches[0])
            # Vision's tight boxes can exclude annotation centers; constrain by row/column.
            candidates = [
                line for line in whole
                if abs(sum(py for _, py in line.polygon) / 4 - y) <= 15
                and (sum(px for px, _ in line.polygon) / 4 < 384) == (x < 384)
            ]
            full_text = max(
                (line.text for line in candidates),
                key=lambda text: score(target, text), default="",
            )
            crop_text = "\n".join(line.text for line in matches[0].lines)
            rows.append({
                "target": target,
                "whole_image": full_text, "whole_similarity": round(score(target, full_text), 3),
                "easyocr_crop": crop_text, "crop_similarity": round(score(target, crop_text), 3),
            })
        self.assertEqual(len({id(region) for region in matched_regions}), 6)
        print("\nApple Vision comparison:\n" + json.dumps({
            "whole_seconds": round(whole_seconds, 3),
            "easyocr_and_vision_seconds_including_detector_load": round(cropped_seconds, 3),
            "whole_lines": len(whole), "easyocr_regions": len(regions),
            "crop_lines": sum(len(region.lines) for region in regions),
            "targets": rows,
            "whole_text": [line.text for line in whole],
            "crop_text": ["\n".join(line.text for line in region.lines) for region in regions],
        }, indent=2))

    def test_highlighted_nigella_line_is_recognized(self):
        lines = vision.recognize_lines_from_bytes(
            (FIXTURES / "handwritten_nigella_crop.png").read_bytes()
        )
        target = "Nigela-Odessa Market Odacase"
        normalize = lambda text: re.sub(r"[^a-z]", "", text.casefold())
        scores = [
            SequenceMatcher(None, normalize(target), normalize(line.text)).ratio()
            for line in lines
        ]
        self.assertGreaterEqual(max(scores, default=0), 0.85, [line.text for line in lines])

    def test_original_page_returns_pixel_regions_and_homs_landrace(self):
        lines = vision.recognize_lines_from_bytes(
            (FIXTURES / "handwritten_seed_inventory.png").read_bytes(), rotation=-90
        )
        self.assertIn("Homs Landrace", [line.text for line in lines])
        self.assertGreater(len(lines), 20)
        for line in lines:
            self.assertGreaterEqual(line.confidence, 0)
            self.assertLessEqual(line.confidence, 1)
            self.assertEqual(len(line.polygon), 4)
            for x, y in line.polygon:
                self.assertGreaterEqual(x, 0)
                self.assertLessEqual(x, 768)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(y, 1024)

    def test_original_page_preview_has_serializable_line_crops(self):
        result = vision.extract_page_result_from_bytes(
            (FIXTURES / "handwritten_seed_inventory.png").read_bytes(), rotation=-90
        )
        json.dumps(result)
        self.assertGreater(len(result["sections"]), 20)
        self.assertEqual(result["text"], "\n".join(section["text"] for section in result["sections"]))
        with Image.open(BytesIO(b64decode(result["source_image"]["data"]))) as source:
            self.assertEqual(source.size, (768, 1024))
            for section in result["sections"]:
                left, top = section["polygon"][0]
                right, bottom = section["polygon"][2]
                with (
                    source.crop((floor(left), floor(top), ceil(right), ceil(bottom))) as expected,
                    Image.open(BytesIO(b64decode(section["image"]["data"]))) as crop,
                ):
                    self.assertEqual(crop.tobytes(), expected.tobytes())


if __name__ == "__main__":
    unittest.main()
from base64 import b64decode
