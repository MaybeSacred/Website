from dataclasses import asdict, is_dataclass
from io import BytesIO
from datetime import UTC, datetime
import importlib
import threading
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from pytesseract import TesseractError, TesseractNotFoundError

from api_support import ApiTestCase, app, library_storage

libraries_router = importlib.import_module("python-pi.data-ingestion-server.routers.libraries")
ocr = importlib.import_module("python-pi.data-ingestion-server.ocr")
library_models = importlib.import_module("python-pi.data-ingestion-server.domain.library")


class LibraryDataclassTests(unittest.TestCase):
    def test_all_library_and_document_models_are_standard_dataclasses(self):
        for name in (
            "LibraryCreationDto", "LibraryUpdateDto", "DocumentCreationDto",
            "DocumentUpdateDto", "Library", "Document", "LibraryDetail",
        ):
            with self.subTest(model=name):
                model = getattr(library_models, name)
                self.assertTrue(is_dataclass(model))
                self.assertFalse(hasattr(model, "model_dump"))
        self.assertEqual(
            asdict(library_models.DocumentCreationDto(name="Document")),
            {"name": "Document", "description": None, "ocr_text": None},
        )
        self.assertEqual(
            asdict(library_models.DocumentUpdateDto()),
            {"name": None, "description": None, "ocr_text": None},
        )


class LibraryEndpointTests(unittest.TestCase):
    def test_easyocr_apple_preview_contract_and_validation(self):
        read = self.mock_storage("read_document", self.document)
        write = self.mock_storage("write_document_image", self.document)
        url = self.document_url + "/image/preview/apple/easyocr"
        with BytesIO() as stream, Image.new("RGB", (20, 20)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with (
            patch.object(libraries_router, "extract_apple_page_result_from_bytes", return_value=self.detection) as scan,
            patch.object(libraries_router, "extract_text_from_bytes") as tesseract,
        ):
            response = self.client.post(url, data={"rotation": "-90"}, files={"image": ("image.png", payload)})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"ocr_text": self.detection["text"], "detection": self.detection})
            scan.assert_called_once_with(payload, rotation=-90, detect_regions=True)
            scan.reset_mock()
            for rotation, upload, status in (
                ("45", payload, 422), ("0", b"invalid", 422),
                ("0", b"x" * (10 * 1024 * 1024 + 1), 413),
            ):
                response = self.client.post(url, data={"rotation": rotation}, files={"image": ("image.png", upload)})
                self.assertEqual(response.status_code, status)
            read.return_value = None
            self.assertEqual(self.client.post(url, files={"image": ("image.png", payload)}).status_code, 404)
            scan.assert_not_called()
            read.return_value = library_storage.Document(**self.document)
            for error, status in (
                (libraries_router.VisionUnavailableError("Requires macOS"), 503),
                (RuntimeError("Detection failed"), 500),
            ):
                scan.side_effect = error
                with self.assertLogs(libraries_router.logger, level="ERROR"):
                    response = self.client.post(url, files={"image": ("image.png", payload)})
                self.assertEqual(response.status_code, status)
            tesseract.assert_not_called()
        self.detector.assert_not_called()
        write.assert_not_awaited()

    def test_apple_preview_runs_in_worker_and_never_saves(self):
        self.mock_storage("read_document", self.document)
        write = self.mock_storage("write_document_image", self.document)
        threads = []
        loop_threads = []

        async def read_document(*args):
            loop_threads.append(threading.get_ident())
            return library_storage.Document(**self.document)

        def recognize(data, *, rotation):
            threads.append(threading.get_ident())
            self.assertEqual(rotation, -90)
            return self.detection

        with BytesIO() as stream, Image.new("RGB", (20, 20)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with (
            patch.object(library_storage, "read_document", side_effect=read_document),
            patch.object(libraries_router, "extract_apple_page_result_from_bytes", side_effect=recognize) as scan,
            patch.object(libraries_router, "extract_text_from_bytes") as tesseract,
        ):
            response = self.client.post(
                self.document_url + "/image/preview/apple", data={"rotation": "-90"},
                files={"image": ("image.png", payload)},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ocr_text": self.detection["text"], "detection": self.detection})
        scan.assert_called_once_with(payload, rotation=-90)
        self.assertNotEqual(threads[0], loop_threads[0])
        write.assert_not_awaited()
        tesseract.assert_not_called()
        self.detector.assert_not_called()

    def test_apple_preview_validation_and_service_errors(self):
        read = self.mock_storage("read_document", self.document)
        write = self.mock_storage("write_document_image", self.document)
        url = self.document_url + "/image/preview/apple"
        with BytesIO() as stream, Image.new("RGB", (20, 20)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(libraries_router, "extract_apple_page_result_from_bytes") as scan:
            for data, upload, status in (
                ({"rotation": "45"}, payload, 422),
                ({}, b"invalid", 422),
                ({}, b"x" * (10 * 1024 * 1024 + 1), 413),
            ):
                response = self.client.post(url, data=data, files={"image": ("image.png", upload)})
                self.assertEqual(response.status_code, status)
            read.return_value = None
            self.assertEqual(self.client.post(url, files={"image": ("image.png", payload)}).status_code, 404)
            scan.assert_not_called()
        read.return_value = library_storage.Document(**self.document)
        for error, status in (
            (libraries_router.VisionUnavailableError("Apple Vision OCR requires macOS"), 503),
            (RuntimeError("Recognition failed"), 500),
        ):
            with (
                patch.object(libraries_router, "extract_apple_page_result_from_bytes", side_effect=error),
                self.assertLogs(libraries_router.logger, level="ERROR"),
            ):
                response = self.client.post(url, files={"image": ("image.png", payload)})
            self.assertEqual(response.status_code, status)
        write.assert_not_awaited()

    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.library = {
            "id": uuid4(), "name": "Library", "creation_date": datetime.now(UTC),
        }
        self.document = {
            "id": uuid4(), "library_id": self.library["id"], "name": "Document",
            "creation_date": datetime.now(UTC), "description": None,
            "ocr_text": None, "has_image": False,
        }
        self.library_url = f"/api/libraries/{self.library['id']}"
        self.document_url = self.library_url + f"/documents/{self.document['id']}"
        self.detection = {
            "rotation": 0, "width": 20, "height": 20,
            "sections": [{
                "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]],
                "image": {
                    "media_type": "image/png", "encoding": "base64",
                    "data": "AAAA", "width": 10, "height": 10,
                },
                "text": "Detected text",
            }],
            "text": "Detected text",
        }
        detector_patch = patch.object(
            libraries_router, "extract_page_result_from_bytes", return_value=self.detection
        )
        self.detector = detector_patch.start()
        self.addCleanup(detector_patch.stop)

    def mock_storage(self, name, result):
        if name in ("read_library", "create_library", "update_library") and result is not None:
            result = library_storage.Library(**result)
        elif name == "read_libraries" and result is not None:
            result = [library_storage.Library(**row) for row in result]
        elif name == "read_documents" and result is not None:
            result = [library_storage.Document(**row) for row in result]
        elif name in ("read_document", "create_document", "update_document",
                      "write_document_image") and result is not None:
            result = library_storage.Document(**result)
        mocked = AsyncMock(return_value=result)
        patcher = patch.object(library_storage, name, mocked)
        patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    def test_library_routes_and_nested_document_serialization(self):
        self.mock_storage("read_libraries", [self.library])
        create = self.mock_storage("create_library", self.library)
        self.mock_storage("read_library", self.library)
        self.mock_storage("read_documents", [self.document])
        update = self.mock_storage("update_library", self.library)
        delete = self.mock_storage("delete_library", True)
        self.assertEqual(self.client.get("/api/libraries/").status_code, 200)
        self.assertEqual(self.client.post("/api/libraries/", json={"name": "Library"}).status_code, 201)
        assert create.await_args is not None
        self.assertEqual(create.await_args.args[0].name, "Library")
        response = self.client.get(self.library_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["documents"][0]["id"], str(self.document["id"]))
        self.assertEqual(self.client.patch(self.library_url, json={"name": "New"}).status_code, 200)
        assert update.await_args is not None
        self.assertEqual(update.await_args.args[1].name, "New")
        self.assertEqual(self.client.delete(self.library_url).status_code, 204)
        delete.assert_awaited_once_with(self.library["id"])

    def test_document_routes_and_nullable_updates(self):
        self.mock_storage("read_library", self.library)
        self.mock_storage("read_documents", [self.document])
        self.mock_storage("create_document", self.document)
        self.mock_storage("read_document", self.document)
        update = self.mock_storage("update_document", self.document)
        self.mock_storage("delete_document", True)
        collection = self.library_url + "/documents/"
        self.assertEqual(self.client.get(collection).status_code, 200)
        self.assertEqual(self.client.post(collection, json={"name": "Document"}).status_code, 201)
        self.assertEqual(self.client.get(self.document_url).status_code, 200)
        self.assertEqual(
            self.client.patch(self.document_url, json={"description": None}).status_code, 200
        )
        assert update.await_args is not None
        self.assertEqual(asdict(update.await_args.args[2])["description"], None)
        self.assertEqual(update.await_args.kwargs, {"updated_fields": {"description"}})
        self.assertEqual(self.client.delete(self.document_url).status_code, 204)

    def test_invalid_metadata_is_rejected_before_storage(self):
        create = self.mock_storage("create_document", self.document)
        update = self.mock_storage("update_document", self.document)
        for payload in ({}, {"name": None}, {"name": " "}, {"name": "X", "extra": 1}):
            self.assertEqual(
                self.client.post(self.library_url + "/documents/", json=payload).status_code, 422
            )
        for payload in ({"name": None}, {"name": ""}, {"description": 42}):
            self.assertEqual(self.client.patch(self.document_url, json=payload).status_code, 422)
        create.assert_not_awaited()
        update.assert_not_awaited()

    def test_document_patch_preserves_exact_set_of_provided_fields(self):
        update = self.mock_storage("update_document", self.document)
        for changes in (
            {}, {"description": None}, {"ocr_text": None},
            {"name": "Renamed"}, {"description": "", "ocr_text": ""},
        ):
            with self.subTest(changes=changes):
                response = self.client.patch(self.document_url, json=changes)
                self.assertEqual(response.status_code, 200, response.text)
                assert update.await_args is not None
                self.assertEqual(
                    update.await_args.kwargs["updated_fields"], set(changes)
                )
                data = asdict(update.await_args.args[2])
                for field, value in changes.items():
                    self.assertEqual(data[field], value)

    def test_missing_resources_are_404(self):
        for name in ("read_library", "read_document", "create_document", "update_document",
                     "write_document_image", "read_document_image"):
            self.mock_storage(name, None)
        self.mock_storage("delete_library", False)
        self.mock_storage("delete_document", False)
        for method, url, payload in (
            ("GET", self.library_url, None),
            ("DELETE", self.library_url, None),
            ("GET", self.library_url + "/documents/", None),
            ("POST", self.library_url + "/documents/", {"name": "X"}),
            ("GET", self.document_url, None),
            ("PATCH", self.document_url, {"ocr_text": None}),
            ("DELETE", self.document_url, None),
            ("GET", self.document_url + "/image", None),
            ("DELETE", self.document_url + "/image", None),
            ("POST", self.document_url + "/image/preview", None),
        ):
            if url.endswith("/preview"):
                response = self.client.post(url, files={"image": ("x.png", b"image")})
                self.assertEqual(response.status_code, 404)
                continue
            self.assertEqual(self.client.request(method, url, json=payload).status_code, 404)

    def test_image_endpoints_validate_and_preserve_original_bytes(self):
        self.mock_storage("read_document", self.document)
        text = "Recognized text\n\n"
        write = self.mock_storage(
            "write_document_image", {**self.document, "has_image": True, "ocr_text": text}
        )
        with BytesIO() as stream, Image.new("RGB", (20, 20), "white") as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        url = self.document_url + "/image"
        with patch.object(libraries_router, "extract_text_from_bytes", return_value=text) as scan:
            response = self.client.post(url + "/preview", files={"image": ("image.png", payload, "text/plain")})
            scan.assert_called_once_with(payload, rotation=0)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["ocr_text"], text)
        self.assertEqual(response.json()["detection"], self.detection)
        self.detector.assert_called_once_with(payload, rotation=0)
        write.assert_not_awaited()
        with patch.object(libraries_router, "extract_text_from_bytes") as scan:
            response = self.client.put(
                url, data={"ocr_text": text}, files={"image": ("image.png", payload)}
            )
            scan.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("detection", response.json())
        write.assert_awaited_once_with(
            self.library["id"], self.document["id"], payload, "image/png", ocr_text=text
        )
        self.mock_storage("read_document_image", (payload, "image/png"))
        response = self.client.get(url)
        self.assertEqual(response.content, payload)
        self.assertEqual(response.headers["content-type"], "image/png")
        write.reset_mock()
        with patch.object(libraries_router, "extract_text_from_bytes") as scan:
            for invalid, expected in ((b"", 422), (b"not an image", 422),
                                      (b"x" * (10 * 1024 * 1024 + 1), 413)):
                response = self.client.put(url, files={"image": ("bad", invalid)})
                self.assertEqual(response.status_code, expected, response.text)
            scan.assert_not_called()
        write.assert_not_awaited()
        self.assertEqual(self.client.put(url).status_code, 422)
        self.assertEqual(self.client.delete(url).status_code, 204)
        write.assert_awaited_once_with(self.library["id"], self.document["id"], None, None)

    def test_upload_calls_ocr_library_off_event_loop_and_saves_blank_text(self):
        self.mock_storage("read_document", self.document)
        write = self.mock_storage(
            "write_document_image", {**self.document, "has_image": True, "ocr_text": ""}
        )
        with BytesIO() as stream, Image.new("RGB", (20, 20), "white") as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        event_loop_threads = []
        worker_threads = []

        async def read_document(*args):
            event_loop_threads.append(threading.get_ident())
            return library_storage.Document(**self.document)

        def recognize(image, **options):
            worker_threads.append(threading.get_ident())
            self.assertEqual(image.size, (20, 20))
            self.assertEqual(options, {"lang": "eng", "config": "", "timeout": 30})
            return ""

        def detect(payload, *, rotation):
            worker_threads.append(threading.get_ident())
            self.assertEqual(rotation, 0)
            return self.detection

        with (
            patch.object(library_storage, "read_document", side_effect=read_document),
            patch.object(ocr.pytesseract, "image_to_string", side_effect=recognize),
            patch.object(libraries_router, "extract_page_result_from_bytes", side_effect=detect),
        ):
            response = self.client.post(
                self.document_url + "/image/preview", files={"image": ("blank.png", payload)}
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["ocr_text"], "")
        self.assertEqual(len(worker_threads), 2)
        for worker in worker_threads:
            self.assertNotEqual(worker, event_loop_threads[0])
        write.assert_not_awaited()
        self.client.put(
            self.document_url + "/image", data={"ocr_text": ""},
            files={"image": ("blank.png", payload)},
        )
        write.assert_awaited_once_with(
            self.library["id"], self.document["id"], payload, "image/png", ocr_text=""
        )

    def test_ocr_failure_does_not_save_image_or_text(self):
        self.mock_storage("read_document", {**self.document, "ocr_text": "Previous"})
        write = self.mock_storage("write_document_image", self.document)
        with BytesIO() as stream, Image.new("RGB", (20, 20)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        for error, status in (
            (TesseractNotFoundError(), 503),
            (TesseractError(1, "OCR failed"), 500),
            (RuntimeError("Tesseract process timeout"), 500),
            (OSError("Temporary file failure"), 500),
        ):
            with self.subTest(error=error):
                with (
                    patch.object(libraries_router, "extract_text_from_bytes", side_effect=error),
                    self.assertLogs(libraries_router.logger, level="ERROR"),
                ):
                    response = self.client.post(
                        self.document_url + "/image/preview", files={"image": ("image.png", payload)}
                    )
                self.assertEqual(response.status_code, status)
                write.assert_not_awaited()

    def test_detection_failure_does_not_save_image_or_text(self):
        self.mock_storage("read_document", self.document)
        write = self.mock_storage("write_document_image", self.document)
        self.detector.side_effect = RuntimeError("Detection failed")
        with BytesIO() as stream, Image.new("RGB", (20, 20)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with (
            patch.object(libraries_router, "extract_text_from_bytes", return_value="Text"),
            self.assertLogs(libraries_router.logger, level="ERROR"),
        ):
            response = self.client.post(
                self.document_url + "/image/preview", files={"image": ("image.png", payload)}
            )
        self.assertEqual(response.status_code, 500)
        write.assert_not_awaited()

    def test_rotation_is_validated_and_forwarded_to_both_engines(self):
        self.mock_storage("read_document", self.document)
        self.mock_storage("write_document_image", self.document)
        with BytesIO() as stream, Image.new("RGB", (20, 20)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(libraries_router, "extract_text_from_bytes", return_value="Text") as scan:
            response = self.client.post(
                self.document_url + "/image/preview", data={"rotation": "-90"},
                files={"image": ("image.png", payload)},
            )
            self.assertEqual(response.status_code, 200)
            scan.assert_called_once_with(payload, rotation=-90)
            self.detector.assert_called_once_with(payload, rotation=-90)
            response = self.client.post(
                self.document_url + "/image/preview", data={"rotation": "45"},
                files={"image": ("image.png", payload)},
            )
            self.assertEqual(response.status_code, 422)

    def test_saving_without_ocr_preserves_text_and_never_runs_ocr(self):
        self.mock_storage("read_document", self.document)
        write = self.mock_storage("write_document_image", self.document)
        with BytesIO() as stream, Image.new("RGB", (20, 10)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(libraries_router, "extract_text_from_bytes") as scan:
            response = self.client.put(
                self.document_url + "/image", files={"image": ("image.png", payload)}
            )
            self.assertEqual(response.status_code, 200)
            scan.assert_not_called()
            self.detector.assert_not_called()
            write.assert_awaited_once_with(
                self.library["id"], self.document["id"], payload, "image/png", ocr_text=None
            )

    def test_invalid_preview_does_not_run_ocr_or_write(self):
        self.mock_storage("read_document", self.document)
        write = self.mock_storage("write_document_image", self.document)
        with patch.object(libraries_router, "extract_text_from_bytes") as scan:
            for payload, status in ((b"", 422), (b"invalid", 422),
                                    (b"x" * (10 * 1024 * 1024 + 1), 413)):
                response = self.client.post(
                    self.document_url + "/image/preview",
                    files={"image": ("bad.png", payload)},
                )
                self.assertEqual(response.status_code, status)
            scan.assert_not_called()
            self.detector.assert_not_called()
            write.assert_not_awaited()


class LibraryStorageTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_dataclass_updates_only_read_existing_metadata(self):
        library_id, document_id = uuid4(), uuid4()
        with (
            patch.object(library_storage, "_connect", AsyncMock()) as connect,
            patch.object(library_storage, "read_document", AsyncMock(return_value=None)) as read,
        ):
            await library_storage.update_document(
                library_id, document_id, library_storage.DocumentUpdateDto(),
                updated_fields=set(),
            )
            read.assert_awaited_once_with(library_id, document_id)
            connect.assert_not_awaited()
        with (
            patch.object(library_storage, "_connect", AsyncMock()) as connect,
            patch.object(library_storage, "read_library", AsyncMock(return_value=None)) as read,
        ):
            await library_storage.update_library(
                library_id, library_storage.LibraryUpdateDto()
            )
            read.assert_awaited_once_with(library_id)
            connect.assert_not_awaited()

    async def test_image_and_text_are_written_in_one_scoped_update(self):
        connection = AsyncMock()
        cursor = AsyncMock()
        cursor.fetchone.return_value = None
        connection.execute.return_value = cursor
        connection.__aenter__.return_value = connection
        library_id, document_id = uuid4(), uuid4()
        for text in ("Extracted\n", "", None):
            with self.subTest(text=text):
                connection.execute.reset_mock()
                with patch.object(library_storage, "_connect", AsyncMock(return_value=connection)):
                    await library_storage.write_document_image(
                        library_id, document_id, b"image", "image/png", ocr_text=text
                    )
                connection.execute.assert_awaited_once()
                query, params = connection.execute.await_args.args
                statement = query.as_string()
                self.assertIn("image = %s, image_media_type = %s", statement)
                self.assertIn("ocr_text = COALESCE(%s, ocr_text)", statement)
                self.assertIn("WHERE library_id = %s AND id = %s", statement)
                self.assertEqual(params, (b"image", "image/png", text, library_id, document_id))

    async def test_partial_update_uses_bound_parameters_and_library_scope(self):
        connection = AsyncMock()
        cursor = AsyncMock()
        cursor.fetchone.return_value = None
        connection.execute.return_value = cursor
        connection.__aenter__.return_value = connection
        library_id, document_id = uuid4(), uuid4()
        data = library_storage.DocumentUpdateDto(description=None, ocr_text="' OR true --")
        with patch.object(library_storage, "_connect", AsyncMock(return_value=connection)):
            result = await library_storage.update_document(
                library_id, document_id, data, updated_fields={"description", "ocr_text"}
            )
        self.assertIsNone(result)
        query, params = connection.execute.await_args.args
        statement = query.as_string()
        self.assertIn('"description" = %s', statement)
        self.assertIn('"ocr_text" = %s', statement)
        self.assertNotIn('"name" =', statement)
        self.assertIn("WHERE library_id = %s AND id = %s", statement)
        self.assertNotIn("' OR true --", statement)
        self.assertEqual(params, (None, "' OR true --", library_id, document_id))


class LibrariesApiTests(ApiTestCase):
    async def create_library(self, name="Library"):
        response = await self.client.post("/api/libraries/", json={"name": name})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def create_document(self, library_id, **fields):
        response = await self.client.post(
            f"/api/libraries/{library_id}/documents/", json={"name": "Document", **fields}
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def test_library_crud_and_cascading_delete(self):
        first = await self.create_library()
        second = await self.create_library("Other")
        document = await self.create_document(first["id"])
        url = f"/api/libraries/{first['id']}"
        self.assertEqual(
            (await self.client.get(url)).json(), {**first, "documents": [document]}
        )
        response = await self.client.patch(url, json={"name": "Renamed"})
        self.assertEqual(response.status_code, 200)
        self.assert_updated_record(response.json(), {**first, "name": "Renamed"})
        response = await self.client.patch(url, json={})
        self.assertEqual(response.json()["name"], "Renamed")
        self.assertEqual((await self.client.delete(url)).status_code, 204)
        self.assertEqual((await self.client.get(url)).status_code, 404)
        self.assertEqual((await self.client.delete(url)).status_code, 404)
        self.assertEqual((await self.client.get("/api/libraries/")).json(), [second])
        async with await library_storage._connect() as connection:
            cursor = await connection.execute(
                "SELECT count(*) AS count FROM documents WHERE library_id = %s", (first["id"],)
            )
            row = await cursor.fetchone()
            self.assertIsNotNone(row)
            assert row is not None
            self.assertEqual(row["count"], 0)

    async def test_document_crud_optional_fields_and_library_isolation(self):
        library = await self.create_library()
        other = await self.create_library("Other")
        document = await self.create_document(library["id"])
        url = f"/api/libraries/{library['id']}/documents/{document['id']}"
        self.assertIsNone(document["description"])
        self.assertIsNone(document["ocr_text"])
        self.assertFalse(document["has_image"])
        expected = document.copy()
        for changes in (
            {"description": "Notes", "ocr_text": "Recognized text"},
            {"name": "Renamed"},
            {"description": None},
            {"ocr_text": ""},
            {"ocr_text": None},
            {},
        ):
            response = await self.client.patch(url, json=changes)
            self.assertEqual(response.status_code, 200, response.text)
            expected.update(changes)
            self.assert_updated_record(response.json(), expected)
            self.assertEqual((await self.client.get(url)).json(), expected)
        self.assertEqual(
            (await self.client.get(f"/api/libraries/{library['id']}/documents/")).json(),
            [expected],
        )
        wrong_url = f"/api/libraries/{other['id']}/documents/{document['id']}"
        for method, payload in (("GET", None), ("PATCH", {"name": "Wrong"}), ("DELETE", None)):
            response = await self.client.request(method, wrong_url, json=payload)
            self.assertEqual(response.status_code, 404)
        self.assertEqual((await self.client.get(url)).json(), expected)
        self.assertEqual((await self.client.delete(url)).status_code, 204)
        self.assertEqual((await self.client.get(url)).status_code, 404)

    async def test_image_upload_replace_download_delete_and_invalid_input(self):
        detector_patch = patch.object(
            libraries_router, "extract_page_result_from_bytes",
            return_value={"rotation": 0, "width": 20, "height": 10, "sections": [], "text": ""},
        )
        detector_patch.start()
        self.addCleanup(detector_patch.stop)
        library = await self.create_library()
        document = await self.create_document(library["id"], ocr_text="Keep this")
        url = f"/api/libraries/{library['id']}/documents/{document['id']}"
        image_url = url + "/image"
        self.assertEqual((await self.client.get(image_url)).status_code, 404)
        for format, content_type in (("PNG", "image/png"), ("JPEG", "image/jpeg")):
            with BytesIO() as stream, Image.new("RGB", (20, 10), "white") as image:
                image.save(stream, format=format)
                payload = stream.getvalue()
            text = f"{format} text\n"
            with patch.object(libraries_router, "extract_text_from_bytes", return_value=text):
                response = await self.client.put(
                    image_url, data={"ocr_text": text},
                    files={"image": ("upload", payload, "application/octet-stream")}
                )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()["has_image"])
            self.assertEqual(response.json()["ocr_text"], text)
            self.assertEqual((await self.client.get(url)).json()["ocr_text"], text)
            response = await self.client.get(image_url)
            self.assertEqual(response.content, payload)
            self.assertEqual(response.headers["content-type"], content_type)
        saved_payload = payload
        for payload, status in ((b"", 422), (b"invalid", 422), (b"x" * (10 * 1024 * 1024 + 1), 413)):
            response = await self.client.put(image_url, files={"image": ("bad", payload)})
            self.assertEqual(response.status_code, status, response.text)
        self.assertEqual((await self.client.get(image_url)).content, saved_payload)
        with (
            patch.object(
                libraries_router, "extract_text_from_bytes",
                side_effect=RuntimeError("Tesseract process timeout"),
            ),
            self.assertLogs(libraries_router.logger, level="ERROR"),
        ):
            response = await self.client.post(
                image_url + "/preview", files={"image": ("replacement", saved_payload)}
            )
        self.assertEqual(response.status_code, 500)
        self.assertEqual((await self.client.get(image_url)).content, saved_payload)
        self.assertEqual((await self.client.get(url)).json()["ocr_text"], text)

        self.assertEqual((await self.client.delete(image_url)).status_code, 204)
        self.assertEqual((await self.client.get(image_url)).status_code, 404)
        self.assertFalse((await self.client.get(url)).json()["has_image"])
        self.assertEqual((await self.client.get(url)).json()["ocr_text"], text)

    async def test_missing_resources_and_validation_do_not_write(self):
        missing = str(uuid4())
        for method, url, payload in (
            ("GET", f"/api/libraries/{missing}", None),
            ("PATCH", f"/api/libraries/{missing}", {"name": "X"}),
            ("DELETE", f"/api/libraries/{missing}", None),
            ("GET", f"/api/libraries/{missing}/documents/", None),
            ("POST", f"/api/libraries/{missing}/documents/", {"name": "X"}),
        ):
            response = await self.client.request(method, url, json=payload)
            self.assertEqual(response.status_code, 404)
        for payload in ({}, {"name": None}, {"name": " "}, {"name": "X", "unknown": 1}):
            self.assertEqual(
                (await self.client.post("/api/libraries/", json=payload)).status_code, 422
            )
        library = await self.create_library()
        url = f"/api/libraries/{library['id']}"
        for payload in ({"name": None}, {"name": ""}):
            self.assertEqual((await self.client.patch(url, json=payload)).status_code, 422)
        for payload in ({}, {"name": None}, {"name": ""}, {"name": "X", "description": 123}):
            self.assertEqual(
                (await self.client.post(url + "/documents/", json=payload)).status_code, 422
            )
        self.assertEqual((await self.client.get(url)).json()["documents"], [])
        self.assertEqual((await self.client.get("/api/libraries/invalid")).status_code, 422)
