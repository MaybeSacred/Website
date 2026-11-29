from base64 import b64decode
import importlib
from io import BytesIO
import json
import re
from difflib import SequenceMatcher
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
detection = importlib.import_module("python-pi.data-ingestion-server.text_detection")
trocr = importlib.import_module("python-pi.data-ingestion-server.trocr")
TARGET_LINES = [
    ("Georgia Rattlesnake", 175, 53),
    ("Golden Midget", 150, 76),
    ("Homs Landrace", 150, 93),
    ("Cali poppy", 470, 25),
    ("Caraway", 460, 46),
    ("Catnip", 460, 65),
]


class TextDetectionTests(unittest.TestCase):
    def test_json_contains_exact_crops_polygons_and_ocr_output(self):
        regions = [
            detection.TextRegion(((0, 0), (10, 0), (10, 10), (0, 10))),
            detection.TextRegion(((0, 10), (10, 10), (10, 20), (0, 20))),
        ]
        with Image.new("RGB", (20, 10), "red") as image:
            with (
                patch.object(trocr, "detect_lines", return_value=regions),
                patch.object(trocr, "extract_text", side_effect=["First\n", "Second"]) as scan,
            ):
                result = json.loads(trocr.extract_page_json(image, rotation=-90))
            self.assertEqual(result["rotation"], -90)
            self.assertEqual((result["width"], result["height"]), (10, 20))
            self.assertEqual(result["text"], "First\n\nSecond")
            self.assertEqual(len(result["sections"]), 2)
            for index, section in enumerate(result["sections"]):
                self.assertEqual(section["polygon"], [list(point) for point in regions[index].polygon])
                self.assertEqual(section["text"], ["First\n", "Second"][index])
                self.assertEqual(section["image"]["media_type"], "image/png")
                self.assertEqual(section["image"]["encoding"], "base64")
                with BytesIO(b64decode(section["image"]["data"], validate=True)) as stream:
                    with Image.open(stream) as decoded:
                        self.assertEqual(decoded.format, "PNG")
                        self.assertEqual(decoded.size, (10, 10))
                        self.assertEqual(decoded.getpixel((0, 0)), (255, 0, 0))
                        self.assertEqual(
                            decoded.size,
                            (section["image"]["width"], section["image"]["height"]),
                        )
                with self.assertRaises(ValueError):
                    scan.call_args_list[index].args[0].load()
            self.assertEqual(image.getpixel((0, 0)), (255, 0, 0))

    def test_json_bytes_helper_and_empty_page(self):
        with BytesIO() as stream, Image.new("RGB", (20, 10)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with (
            patch.object(trocr, "detect_lines", return_value=[]),
            patch.object(trocr, "extract_text") as recognize,
        ):
            result = json.loads(trocr.extract_page_json_from_bytes(payload, rotation=-90))
        self.assertEqual(result, {
            "rotation": -90, "width": 10, "height": 20, "sections": [], "text": "",
            "source_image": result["source_image"],
        })
        recognize.assert_not_called()

    def test_preview_source_and_crop_share_exif_normalized_rotated_pixels(self):
        region = detection.TextRegion(((0, 0), (5, 0), (5, 5), (0, 5)))
        with Image.new("RGB", (20, 10), "red") as image:
            image.putpixel((0, 0), (0, 255, 0))
            image.getexif()[274] = 6
            with (
                patch.object(trocr, "detect_lines", return_value=[region]) as detect,
                patch.object(trocr, "extract_text", return_value="Text"),
            ):
                result = json.loads(trocr.extract_page_json(image, rotation=180))
            self.assertEqual((result["width"], result["height"]), (10, 20))
            self.assertEqual(image.size, (20, 10))
            self.assertEqual(image.getexif()[274], 6)
            with (
                Image.open(BytesIO(b64decode(result["source_image"]["data"]))) as source,
                Image.open(BytesIO(b64decode(result["sections"][0]["image"]["data"]))) as crop,
            ):
                self.assertEqual(source.size, (10, 20))
                self.assertNotIn(274, source.getexif())
                self.assertEqual(source.getpixel((0, 19)), (0, 255, 0))
                with source.crop((0, 0, 5, 5)) as expected:
                    self.assertEqual(crop.tobytes(), expected.tobytes())
            self.assertEqual(detect.call_count, 1)

    def test_detects_horizontal_and_slanted_regions_clips_and_sorts(self):
        reader = Mock()
        reader.detect.return_value = (
            [[[10, 25, 20, 30], [-2, 15, -3, 10]]],
            [[[[20, 4], [35, 2], [36, 12], [21, 14]]]],
        )
        with Image.new("RGB", (40, 35)) as image:
            with patch.object(detection, "_load_detector", return_value=reader):
                regions = detection.detect_lines(image)
            self.assertEqual(len(regions), 3)
            self.assertEqual(regions[0].polygon, ((0, 0), (17, 0), (17, 12), (0, 12)))
            with regions[0].crop(image) as crop:
                self.assertEqual(crop.size, (17, 12))
            with regions[1].crop(image) as crop:
                self.assertGreater(crop.width, 0)
                self.assertGreater(crop.height, 0)
            self.assertEqual(image.size, (40, 35))
        reader.detect.assert_called_once()

    def test_fragments_merge_within_a_row_not_across_rows_or_columns(self):
        reader = Mock()
        reader.detect.return_value = (
            [[[10, 50, 10, 25], [55, 100, 7, 22],
              [10, 50, 32, 47], [55, 100, 32, 47],
              [180, 220, 10, 25]]],
            [[]],
        )
        with Image.new("RGB", (250, 100)) as image:
            with patch.object(detection, "_load_detector", return_value=reader):
                regions = detection.detect_lines(image)
        self.assertEqual(len(regions), 3)
        self.assertAlmostEqual(regions[0].polygon[0][0], 7.3)
        self.assertGreater(regions[0].polygon[1][0], 100)
        self.assertGreater(regions[-1].polygon[0][1], 25)
        self.assertEqual(reader.detect.call_args.kwargs["low_text"], 0.7)

    def test_detector_is_cached_without_loading_easyocr_recognizer(self):
        detection._load_detector.cache_clear()
        self.addCleanup(detection._load_detector.cache_clear)
        with patch.object(detection.easyocr, "Reader") as reader:
            self.assertIs(detection._load_detector(), detection._load_detector())
            reader.assert_called_once_with(
                ["en"], gpu=False, recognizer=False, verbose=False
            )

    def test_page_pipeline_rotates_and_recognizes_owned_crops_in_order(self):
        regions = [
            detection.TextRegion(((0, 0), (10, 0), (10, 10), (0, 10))),
            detection.TextRegion(((0, 10), (10, 10), (10, 20), (0, 20))),
        ]
        with Image.new("RGB", (20, 10)) as image:
            def detect(upright):
                self.assertEqual(upright.size, (10, 20))
                return regions

            with (
                patch.object(trocr, "detect_lines", side_effect=detect),
                patch.object(trocr, "extract_text", side_effect=["First\n", "Second"]) as scan,
            ):
                self.assertEqual(trocr.extract_page_text(image, rotation=-90), "First\n\nSecond")
            self.assertEqual(image.size, (20, 10))
            for call in scan.call_args_list:
                with self.assertRaises(ValueError):
                    call.args[0].load()

    def test_bytes_pipeline_forwards_rotation(self):
        with BytesIO() as stream, Image.new("RGB", (20, 10)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(trocr, "extract_page_text", return_value="Text") as recognize:
            self.assertEqual(trocr.extract_page_text_from_bytes(payload, rotation=-90), "Text")
            self.assertEqual(recognize.call_args.kwargs, {"rotation": -90})

    def test_empty_detection_returns_empty_text_without_recognition(self):
        with Image.new("RGB", (20, 10)) as image:
            with (
                patch.object(trocr, "detect_lines", return_value=[]),
                patch.object(trocr, "extract_text") as recognize,
            ):
                self.assertEqual(trocr.extract_page_text(image), "")
                recognize.assert_not_called()

    def test_recognition_failure_closes_crop_and_propagates(self):
        region = detection.TextRegion(((0, 0), (10, 0), (10, 10), (0, 10)))
        with Image.new("RGB", (20, 20)) as image:
            with (
                patch.object(trocr, "detect_lines", return_value=[region]),
                patch.object(trocr, "extract_text", side_effect=RuntimeError("Inference failed")) as scan,
            ):
                with self.assertRaisesRegex(RuntimeError, "Inference failed"):
                    trocr.extract_page_text(image)
            with self.assertRaises(ValueError):
                scan.call_args.args[0].load()

    def test_detector_errors_and_degenerate_regions_are_explicit(self):
        with Image.new("RGB", (20, 10)) as image:
            with patch.object(detection, "_load_detector", side_effect=OSError("Download failed")):
                with self.assertRaisesRegex(OSError, "Download failed"):
                    detection.detect_lines(image)
            reader = Mock()
            reader.detect.return_value = ([[[0, 0, 0, 5]]], [[]])
            with patch.object(detection, "_load_detector", return_value=reader):
                with self.assertRaisesRegex(ValueError, "degenerate"):
                    detection.detect_lines(image)


@unittest.skipUnless(
    os.getenv("RUN_TROCR_INTEGRATION") == "1",
    "Set RUN_TROCR_INTEGRATION=1 to run real detection and recognition",
)
class OriginalPhotoDetectionTests(unittest.TestCase):
    def test_first_three_lines_in_each_column_are_separate_regions(self):
        fixture = Path(__file__).parent / "fixtures" / "handwritten_seed_inventory.png"
        # Annotation centers identify expected lines, not crops used by detection.
        with Image.open(fixture) as photo, photo.rotate(-90, expand=True) as upright:
            regions = detection.detect_lines(upright)
            matched = []
            for name, x, y in TARGET_LINES:
                candidates = [
                    region for region in regions
                    if min(px for px, _ in region.polygon) <= x <= max(px for px, _ in region.polygon)
                    and min(py for _, py in region.polygon) <= y <= max(py for _, py in region.polygon)
                ]
                self.assertEqual(len(candidates), 1, name)
                matched.append(candidates[0])
            self.assertEqual(len({id(region) for region in matched}), 6)

    @unittest.expectedFailure
    def test_six_automatic_line_crops_recognize_at_least_eighty_percent_of_text(self):
        fixture = Path(__file__).parent / "fixtures" / "handwritten_seed_inventory.png"
        with Image.open(fixture) as photo, photo.rotate(-90, expand=True) as upright:
            regions = detection.detect_lines(upright)
            results = []
            for name, x, y in TARGET_LINES:
                region = next(
                    region for region in regions
                    if min(px for px, _ in region.polygon) <= x <= max(px for px, _ in region.polygon)
                    and min(py for _, py in region.polygon) <= y <= max(py for _, py in region.polygon)
                )
                with region.crop(upright) as crop:
                    text = trocr.extract_text(crop)
                normalize = lambda value: re.sub(r"[^a-z0-9]", "", value.casefold())
                score = SequenceMatcher(None, normalize(name), normalize(text)).ratio()
                results.append((name, text, score))
            self.assertTrue(
                all(score >= 0.8 for _, _, score in results),
                f"Each line must reach 80% normalized similarity: {results}",
            )

    def test_original_photo_json_contains_real_image_slices_and_output(self):
        payload = (
            Path(__file__).parent / "fixtures" / "handwritten_seed_inventory.png"
        ).read_bytes()
        result = json.loads(trocr.extract_page_json_from_bytes(payload, rotation=-90))
        self.assertGreater(len(result["sections"]), 20)
        with Image.open(BytesIO(b64decode(result["source_image"]["data"]))) as source:
            self.assertEqual(source.size, (result["width"], result["height"]))
            for section in result["sections"]:
                points = section["polygon"]
                region = detection.TextRegion((
                    tuple(points[0]), tuple(points[1]), tuple(points[2]), tuple(points[3]),
                ))
                with (
                    region.crop(source) as expected,
                    Image.open(BytesIO(b64decode(section["image"]["data"]))) as actual,
                ):
                    self.assertEqual(actual.tobytes(), expected.tobytes())
        self.assertEqual(result["text"], "\n".join(
            section["text"] for section in result["sections"]
        ))
        for section in result["sections"]:
            with BytesIO(b64decode(section["image"]["data"], validate=True)) as stream:
                with Image.open(stream) as crop:
                    crop.load()
                    self.assertEqual(crop.format, "PNG")
                    self.assertEqual(crop.size, (
                        section["image"]["width"], section["image"]["height"],
                    ))
            self.assertEqual(len(section["polygon"]), 4)

    def test_original_photo_has_detected_and_cropable_regions(self):
        fixture = Path(__file__).parent / "fixtures" / "handwritten_seed_inventory.png"
        with Image.open(fixture) as photo, photo.rotate(-90, expand=True) as upright:
            regions = detection.detect_lines(upright)
            self.assertGreater(len(regions), 20)
            self.assertTrue(any(
                min(x for x, _ in region.polygon) < upright.width / 2
                for region in regions
            ))
            self.assertTrue(any(
                min(x for x, _ in region.polygon) > upright.width / 2
                for region in regions
            ))
            for region in regions:
                with region.crop(upright) as crop:
                    self.assertGreater(crop.width, 1)
                    self.assertGreater(crop.height, 1)

    @unittest.expectedFailure
    def test_automatic_original_photo_contains_georgia_rattlesnake(self):
        payload = (
            Path(__file__).parent / "fixtures" / "handwritten_seed_inventory.png"
        ).read_bytes()
        text = trocr.extract_page_text_from_bytes(payload, rotation=-90)
        self.assertIn("georgia rattlesnake", text.casefold())
