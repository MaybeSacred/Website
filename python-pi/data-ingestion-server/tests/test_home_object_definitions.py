import asyncio
import importlib
import unittest
from io import BytesIO
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from PIL import Image

from api_support import ApiTestCase, PACKAGE, app, home_object_payload, storage

definition_storage = importlib.import_module(f"{PACKAGE}.home_object_definition_data")


class DefinitionValidationTests(unittest.TestCase):
    def test_uploaded_image_urls_include_native_api_prefix_once(self):
        definition_id = uuid4()
        definition = definition_storage.HomeObjectDefinition(
            id=definition_id, name="Planter", descriptive_image=None,
            urls=[], description=None, symbol=None,
        )
        with BytesIO() as stream, Image.new("RGB", (4, 4)) as image:
            image.save(stream, format="PNG")
            payload = stream.getvalue()
        with patch.object(definition_storage, "read_definition", AsyncMock(return_value=definition)):
            for kind, storage_method in (
                ("symbol", "write_symbol_image"), ("descriptive", "write_definition_image"),
            ):
                path = f"/api/home-object-definitions/{definition_id}/{kind}-image"
                with patch.object(definition_storage, storage_method, AsyncMock(return_value=definition)) as write:
                    response = self.client.put(path, files={"image": ("image.png", payload)})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(write.call_args.args[3], f"http://testserver{path}")

    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_invalid_create_and_update_fields_never_reach_storage(self):
        invalid = [
            {"name": ""}, {"name": "   "}, {"name": None}, {"extra": True},
            {"urls": None}, {"urls": ["javascript:alert(1)"]},
            {"urls": ["https://example.com", "https://example.com/"]},
            {"descriptive_image": "data:image/png;base64,123"},
            {"symbol": {"type": "triangle", "color": "#FF000000"}},
            {"symbol": {"type": "square"}},
            {"symbol": {"type": "circle", "color": "#ffffff"}},
            {"symbol": {"type": "star", "color": "red"}},
            {"symbol": {"type": "star", "color": "#FF00GG00"}},
            {"symbol": {"type": "image", "image": "file:///tmp/image.png"}},
            {"symbol": {"type": "image"}},
            {"symbol": {"type": "image", "image": "https://example.com/a.png", "color": "#FF000000"}},
            {"symbol": {"type": "square", "color": "#FF000000", "image": "https://example.com/a.png"}},
        ]
        with patch.object(definition_storage, "create_definition", AsyncMock()) as create, \
             patch.object(definition_storage, "update_definition", AsyncMock()) as update:
            self.assertEqual(self.client.post("/api/home-object-definitions/", json={}).status_code, 422)
            for changes in invalid:
                with self.subTest(changes=changes):
                    self.assertEqual(self.client.post("/api/home-object-definitions/", json={
                        "name": "definition", **changes,
                    }).status_code, 422)
                    self.assertEqual(self.client.patch(f"/api/home-object-definitions/{uuid4()}", json=changes).status_code, 422)
            create.assert_not_awaited()
            update.assert_not_awaited()
        for method in ("get", "patch", "delete"):
            kwargs = {"json": {}} if method == "patch" else {}
            self.assertEqual(getattr(self.client, method)("/api/home-object-definitions/invalid", **kwargs).status_code, 422)
        schema = self.client.get("/api/openapi.json").json()["components"]["schemas"]
        self.assertEqual(schema["HomeObjectDefinitionCreationDto"]["properties"]["symbol"]["anyOf"][0]["discriminator"]["propertyName"], "type")

    def test_storage_failure_propagates(self):
        with patch.object(definition_storage, "read_definitions", AsyncMock(side_effect=RuntimeError("offline"))):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                self.client.get("/api/home-object-definitions/")


class DefinitionApiTests(ApiTestCase):
    async def create_definition(self, **values):
        response = await self.client.post("/api/home-object-definitions/", json={"name": "Definition", **values})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def test_create_list_read_update_clear_delete_and_metadata(self):
        self.assertEqual((await self.client.get("/api/home-object-definitions/")).json(), [])
        definition = await self.create_definition(
            name="  Planter  ", descriptive_image="https://example.com/planter.png",
            urls=["https://example.com/product", "https://example.com/manual"],
            description="A reusable planter", symbol={"type": "square", "color": "#FF7F9A57"},
        )
        path = f"/api/home-object-definitions/{definition['id']}"
        self.assertEqual(str(UUID(definition["id"])), definition["id"])
        self.assertEqual(definition["name"], "Planter")
        self.assertEqual(definition["metadata"]["created_date"], definition["metadata"]["last_updated_date"])
        self.assertEqual((await self.client.get(path)).json(), definition)
        self.assertEqual((await self.client.get("/api/home-object-definitions/")).json(), [definition])
        for symbol in (
            {"type": "circle", "color": "#800000ff"},
            {"type": "star", "color": "#FFFFCC00"},
            {"type": "image", "image": "https://example.com/symbol.png"},
        ):
            response = await self.client.patch(path, json={"symbol": symbol})
            self.assertEqual(response.status_code, 200, response.text)
            updated = response.json()
            self.assertEqual(updated["symbol"], symbol)
            self.assertEqual(updated["description"], definition["description"])
            self.assertEqual(updated["metadata"]["created_date"], definition["metadata"]["created_date"])
            self.assertGreater(updated["metadata"]["last_updated_date"], definition["metadata"]["last_updated_date"])
            self.assertEqual((await self.client.get(path)).json(), updated)
            definition = updated
        self.assertEqual((await self.client.patch(path, json={})).json(), definition)
        self.assertEqual((await self.client.patch(path, json={"name": "Planter"})).json(), definition)
        updated = await self.client.patch(path, json={
            "name": "Renamed", "descriptive_image": None, "description": None, "urls": [], "symbol": None,
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["name"], "Renamed")
        for field in ("descriptive_image", "description", "symbol"):
            self.assertIsNone(updated.json()[field])
        self.assertEqual(updated.json()["urls"], [])
        self.assertEqual((await self.client.delete(path)).status_code, 204)
        for method in ("get", "patch", "delete"):
            kwargs = {"json": {}} if method == "patch" else {}
            self.assertEqual((await getattr(self.client, method)(path, **kwargs)).status_code, 404)

    async def test_name_only_definition_defaults(self):
        definition = await self.create_definition()
        self.assertEqual(definition["urls"], [])
        for field in ("descriptive_image", "description", "symbol"):
            self.assertIsNone(definition[field])

    async def test_home_object_reference_create_replace_preserve_clear_and_delete_conflict(self):
        a, b = await self.create_definition(name="a"), await self.create_definition(name="b")
        id = str(uuid4())
        response = await self.client.post(f"/api/home-objects/{id}", json={
            **home_object_payload(), "definition_id": a["id"],
        })
        self.assertEqual(response.status_code, 200, response.text)
        path = f"/api/home-objects/{id}"
        self.assertEqual((await self.client.get(path)).json()["definition_id"], a["id"])
        self.assertEqual((await self.client.get("/api/home-objects/")).json()[0]["definition_id"], a["id"])
        for change in ({}, {"name": "Renamed"}, {"definition_id": a["id"]}):
            self.assertEqual((await self.client.post(f"{path}/update", json=change)).status_code, 200)
            self.assertEqual((await self.client.get(path)).json()["definition_id"], a["id"])
        self.assertEqual((await self.client.delete(f"/api/home-object-definitions/{a['id']}")).status_code, 409)
        self.assertEqual((await self.client.post(f"{path}/update", json={"definition_id": b["id"]})).status_code, 200)
        self.assertEqual((await self.client.get(path)).json()["definition_id"], b["id"])
        self.assertEqual((await self.client.delete(f"/api/home-object-definitions/{a['id']}")).status_code, 204)
        self.assertEqual((await self.client.post(f"{path}/update", json={"definition_id": None})).status_code, 200)
        self.assertIsNone((await self.client.get(path)).json()["definition_id"])
        self.assertEqual((await self.client.delete(f"/api/home-object-definitions/{b['id']}")).status_code, 204)

    async def test_invalid_references_never_write_and_default_is_null(self):
        id = await self.create_home_object()
        original = (await self.client.get(f"/api/home-objects/{id}")).json()
        self.assertIsNone(original["definition_id"])
        for definition_id in (str(uuid4()), "invalid"):
            response = await self.client.post(f"/api/home-objects/{id}/update", json={
                "name": "Should not persist", "definition_id": definition_id,
            })
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual((await self.client.get(f"/api/home-objects/{id}")).json(), original)
            for url in ("/api/home-objects/", f"/api/home-objects/{uuid4()}"):
                response = await self.client.post(url, json={
                    **home_object_payload("invalid"), "definition_id": definition_id,
                })
                self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual((await self.client.get("/api/home-objects/")).json(), [original])

    async def test_tower_plant_definition_is_accessed_through_home_object(self):
        definition = await self.create_definition()
        parent = await self.create_home_object("tower")
        response = await self.client.post("/api/plant-towers/", json={
            "parent_home_object": parent, "sections": [{"plant_slots": [{"plants": []}]}],
        })
        tower = response.json()
        url = f"/api/plant-towers/{tower['id']}/sections/0/slots/0/plants"
        plant = await self.create_plant_record("Basil")
        response = await self.client.post(f"/api/home-objects/{plant['home_object_id']}/update", json={
            "definition_id": definition["id"],
        })
        self.assertEqual(response.status_code, 200, response.text)
        response = await self.client.post(url, json={"plant_id": plant["id"]})
        self.assertEqual(response.status_code, 201, response.text)
        plant = response.json()
        self.assertNotIn("definition_id", plant)
        self.assertEqual((await self.client.get(f"/api/home-objects/{plant['home_object_id']}")).json()["definition_id"], definition["id"])
        before = (await self.client.get(f"/api/plant-towers/{tower['id']}")).json()
        response = await self.client.post(url, json={
            "plant_id": str(uuid4()),
        })
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual((await self.client.get(f"/api/plant-towers/{tower['id']}")).json(), before)
        self.assertEqual((await self.client.delete(f"/api/home-object-definitions/{definition['id']}")).status_code, 409)
        self.assertEqual((await self.client.delete(f"{url}/{plant['id']}")).status_code, 204)
        self.assertEqual((await self.client.delete(f"/api/home-object-definitions/{definition['id']}")).status_code, 409)
        self.assertEqual((await self.client.post(f"/api/home-objects/{plant['home_object_id']}/update", json={
            "definition_id": None,
        })).status_code, 200)
        self.assertEqual((await self.client.delete(f"/api/home-object-definitions/{definition['id']}")).status_code, 204)

    async def test_concurrent_reference_and_definition_deletion_preserve_integrity(self):
        definition = await self.create_definition()
        id = await self.create_home_object()
        attach, delete = await asyncio.gather(
            self.client.post(f"/api/home-objects/{id}/update", json={"definition_id": definition["id"]}),
            self.client.delete(f"/api/home-object-definitions/{definition['id']}"),
        )
        self.assertIn((attach.status_code, delete.status_code), ((200, 409), (422, 204)))
        record = (await self.client.get(f"/api/home-objects/{id}")).json()
        self.assertEqual(record["definition_id"], definition["id"] if attach.status_code == 200 else None)

    async def test_migration_preserves_objects_and_rolls_back_atomically(self):
        id = await self.create_home_object()
        before = (await self.client.get(f"/api/home-objects/{id}")).json()
        async with await storage._connect() as connection:
            await connection.execute("DROP TABLE plants; ALTER TABLE home_objects DROP COLUMN definition_id; DROP TABLE home_object_definitions;")
            await connection.execute("DELETE FROM versions WHERE version IN (9, 10, 11, 12, 13);")
        migrate = storage.migration_version_9

        async def fail_migration(connection):
            await migrate(connection)
            raise RuntimeError("migration failed")

        with patch.object(storage, "migration_version_9", fail_migration):
            with self.assertRaisesRegex(RuntimeError, "migration failed"):
                await storage.initialize_database()
        async with await storage._connect() as connection:
            cursor = await connection.execute("SELECT to_regclass('home_object_definitions') AS table_name;")
            row = await cursor.fetchone()
            assert row is not None
            self.assertIsNone(row["table_name"])
            cursor = await connection.execute("SELECT version FROM versions WHERE version = 9")
            self.assertIsNone(await cursor.fetchone())
        await storage.initialize_database()
        await storage.initialize_database()
        self.assertEqual((await self.client.get(f"/api/home-objects/{id}")).json(), before)
        for symbol in ({}, {"type": "triangle", "color": "#FF000000"}, {"type": "star"}, {"type": "image"}):
            with self.assertRaises(psycopg.errors.CheckViolation):
                async with await storage._connect() as connection:
                    await connection.execute(
                        "INSERT INTO home_object_definitions (id, name, symbol) VALUES (%s, %s, %s)",
                        (uuid4(), "invalid", Jsonb(symbol)),
                    )

    async def test_symbol_image_upload_read_replace_and_clear(self):
        definition = await self.create_definition()
        path = f"/api/home-object-definitions/{definition['id']}"
        output = BytesIO()
        Image.new("RGB", (40, 50), "purple").save(output, format="PNG")
        data = output.getvalue()
        self.assertEqual((await self.client.get(f"{path}/symbol-image")).status_code, 404)
        for name, content, code in (
            ("invalid.png", b"invalid", 422),
            ("large.png", b"x" * (10 * 1024 * 1024 + 1), 413),
        ):
            response = await self.client.put(f"{path}/symbol-image", files={"image": (name, content, "image/png")})
            self.assertEqual(response.status_code, code, response.text)
        response = await self.client.put(f"{path}/symbol-image", files={"image": ("symbol.png", data, "image/png")})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["symbol"], {"type": "image", "image": f"http://test{path}/symbol-image"})
        self.assertEqual((await self.client.get(path)).json(), response.json())
        image = await self.client.get(f"{path}/symbol-image")
        self.assertEqual(image.content, data)
        self.assertEqual(image.headers["content-type"], "image/png")
        # Metadata-only writes do not clear the uploaded symbol.
        await self.client.patch(path, json={"description": "New description"})
        self.assertEqual((await self.client.get(f"{path}/symbol-image")).content, data)
        response = await self.client.patch(path, json={"symbol": {"type": "circle", "color": "#FF000000"}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((await self.client.get(f"{path}/symbol-image")).status_code, 404)
        self.assertEqual((await self.client.put(
            f"/api/home-object-definitions/{uuid4()}/symbol-image", files={"image": ("s.png", data, "image/png")},
        )).status_code, 404)

    async def test_descriptive_image_upload_preserves_symbol_and_can_be_replaced_or_cleared(self):
        definition = await self.create_definition(symbol={"type": "star", "color": "#FF016372"})
        path = f"/api/home-object-definitions/{definition['id']}"
        image_path = f"{path}/descriptive-image"
        output = BytesIO()
        Image.new("RGB", (64, 48), "green").save(output, format="PNG")
        data = output.getvalue()
        self.assertEqual((await self.client.get(image_path)).status_code, 404)
        for content, code in ((b"invalid", 422), (b"x" * (10 * 1024 * 1024 + 1), 413)):
            result = await self.client.put(image_path, files={"image": ("s.png", content, "image/png")})
            self.assertEqual(result.status_code, code)
            self.assertEqual((await self.client.get(path)).json(), definition)
        uploaded = await self.client.put(image_path, files={"image": ("s.png", data, "image/png")})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        self.assertEqual(uploaded.json()["descriptive_image"], f"http://test{image_path}")
        self.assertEqual(uploaded.json()["symbol"], definition["symbol"])
        fetched = await self.client.get(image_path)
        self.assertEqual(fetched.content, data)
        self.assertEqual(fetched.headers["content-type"], "image/png")
        await self.client.patch(path, json={"urls": ["https://example.com/manual"]})
        self.assertEqual((await self.client.get(image_path)).content, data)
        await self.client.patch(path, json={"descriptive_image": "https://example.com/external.png"})
        self.assertEqual((await self.client.get(image_path)).status_code, 404)
        await self.client.put(image_path, files={"image": ("s.png", data, "image/png")})
        await self.client.patch(path, json={"descriptive_image": None})
        self.assertIsNone((await self.client.get(path)).json()["descriptive_image"])
        self.assertEqual((await self.client.get(image_path)).status_code, 404)
