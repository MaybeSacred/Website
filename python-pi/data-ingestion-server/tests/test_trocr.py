import importlib
from io import BytesIO
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image, UnidentifiedImageError

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
trocr = importlib.import_module("python-pi.data-ingestion-server.trocr")


class TrOcrTests(unittest.TestCase):
    def test_rotates_crops_and_preserves_original_image(self):
        processor, model = Mock(), Mock()
        processor.image_processor = Mock(spec=trocr.ViTImageProcessor)
        processor.batch_decode.return_value = ["Georgia Rattlesnake ."]

        def process(*, images, return_tensors):
            self.assertEqual(images.mode, "RGB")
            self.assertEqual(images.size, (8, 12))
            self.assertEqual(return_tensors, "pt")
            return Mock(pixel_values="pixels")

        processor.image_processor.side_effect = process
        with Image.new("L", (20, 10), 255) as image:
            with patch.object(trocr, "_load_model", return_value=(processor, model)):
                self.assertEqual(
                    trocr.extract_text(image, rotation=-90, crop=(1, 2, 9, 14)),
                    "Georgia Rattlesnake .",
                )
            self.assertEqual(image.size, (20, 10))
            self.assertEqual(image.getpixel((0, 0)), 255)
        model.generate.assert_called_once_with("pixels", max_new_tokens=128)

    def test_bytes_helper_forwards_options_and_closes_image(self):
        with BytesIO() as stream, Image.new("RGB", (20, 10)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(trocr, "extract_text", return_value="Text") as recognize:
            self.assertEqual(
                trocr.extract_text_from_bytes(payload, rotation=-90, crop=(0, 0, 10, 20)),
                "Text",
            )
            self.assertEqual(recognize.call_args.kwargs, {
                "rotation": -90, "crop": (0, 0, 10, 20),
            })
            decoded = recognize.call_args.args[0]
        with self.assertRaises(ValueError):
            decoded.load()

    def test_invalid_images_and_crops_do_not_load_model(self):
        with patch.object(trocr, "_load_model") as load:
            with self.assertRaises(UnidentifiedImageError):
                trocr.extract_text_from_bytes(b"invalid")
            with Image.new("RGB", (20, 10)) as image:
                for crop in ((-1, 0, 20, 10), (0, 0, 21, 10), (1, 1, 1, 5)):
                    with self.assertRaises(ValueError):
                        trocr.extract_text(image, crop=crop)
            load.assert_not_called()

    def test_model_load_errors_propagate(self):
        with Image.new("RGB", (20, 10)) as image:
            with patch.object(trocr, "_load_model", side_effect=OSError("Model unavailable")):
                with self.assertRaisesRegex(OSError, "Model unavailable"):
                    trocr.extract_text(image)

    def test_model_is_cached_and_put_in_evaluation_mode(self):
        trocr._load_model.cache_clear()
        self.addCleanup(trocr._load_model.cache_clear)
        with (
            patch.object(trocr.TrOCRProcessor, "from_pretrained") as processor,
            patch.object(trocr.VisionEncoderDecoderModel, "from_pretrained") as model,
        ):
            model.return_value = Mock(spec=trocr.VisionEncoderDecoderModel)
            first = trocr._load_model()
            self.assertIs(first, trocr._load_model())
            processor.assert_called_once_with(trocr.MODEL_ID, use_fast=False)
            model.assert_called_once_with(trocr.MODEL_ID)
            model.return_value.eval.assert_called_once()


@unittest.skipUnless(
    os.getenv("RUN_TROCR_INTEGRATION") == "1",
    "Set RUN_TROCR_INTEGRATION=1 to load the real handwriting model",
)
class OriginalPhotoTrOcrTests(unittest.TestCase):
    def test_original_photo_first_line_reads_georgia_rattlesnake(self):
        payload = (
            Path(__file__).parent / "fixtures" / "handwritten_seed_inventory.png"
        ).read_bytes()
        text = trocr.extract_text_from_bytes(
            payload, rotation=-90, crop=(72, 27, 280, 70)
        )
        self.assertEqual(text, "Georgia Rattlesnake .")
        self.assertEqual(text.casefold().rstrip(" ."), "georgia rattlesnake")


if __name__ == "__main__":
    unittest.main()
