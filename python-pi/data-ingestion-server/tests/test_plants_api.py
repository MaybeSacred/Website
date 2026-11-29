import importlib
import unittest
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from api_support import ApiTestCase, PACKAGE, app, storage

plant_storage = importlib.import_module(f"{PACKAGE}.plant_data")


def plant_payload(home_object_id=None, **changes):
    return {
        "home_object_id": home_object_id or str(uuid4()),
        "planted_date": "2026-03-01",
        "expected_harvest_date": "2026-06-15",
        **changes,
    }


class PlantValidationTests(unittest.TestCase):
    def test_invalid_inputs_never_reach_storage(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        invalid_changes = [
            {"home_object_id": None}, {"definition_id": str(uuid4())},
            {"home_object_id": "invalid"},
            {"planted_date": "2026-02-30"}, {"expected_harvest_date": "not a date"},
            {"notes": 42}, {"unexpected": True},
        ]
        with patch.object(plant_storage, "create_plant", AsyncMock()) as create, \
             patch.object(plant_storage, "update_plant", AsyncMock()) as update:
            for changes in invalid_changes:
                with self.subTest(changes=changes):
                    self.assertEqual(client.post("/api/plants/", json={**plant_payload(), **changes}).status_code, 422)
                    self.assertEqual(client.patch(f"/api/plants/{uuid4()}", json=changes).status_code, 422)
            for field in ("home_object_id",):
                payload = plant_payload()
                del payload[field]
                self.assertEqual(client.post("/api/plants/", json=payload).status_code, 422)
            create.assert_not_awaited()
            update.assert_not_awaited()
        for method in ("get", "patch", "delete"):
            kwargs = {"json": {}} if method == "patch" else {}
            self.assertEqual(getattr(client, method)("/api/plants/invalid", **kwargs).status_code, 422)
        schemas = client.get("/api/openapi.json").json()["components"]["schemas"]
        self.assertIn({"type": "string", "format": "date"},
                      schemas["PlantCreationDto"]["properties"]["planted_date"]["anyOf"])
        for model in ("Plant", "PlantCreationDto", "PlantUpdateDto"):
            self.assertNotIn("definition_id", schemas[model]["properties"])

    def test_storage_errors_are_not_hidden(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        with patch.object(plant_storage, "read_plants", AsyncMock(side_effect=RuntimeError("offline"))):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                client.get("/api/plants/")


class PlantApiTests(ApiTestCase):
    async def test_optional_date_migration_preserves_existing_dates(self):
        home_id = await self.create_home_object()
        plant = await self.create_plant(home_id)
        async with await storage._connect() as connection:
            await connection.execute(
                "ALTER TABLE plants ALTER COLUMN planted_date SET NOT NULL, "
                "ALTER COLUMN expected_harvest_date SET NOT NULL;"
            )
            await connection.execute("DELETE FROM versions WHERE version = 13;")
        await storage.initialize_database()
        await storage.initialize_database()
        self.assertEqual((await self.client.get(f"/api/plants/{plant['id']}")).json(), plant)
        response = await self.client.post("/api/plants/", json={"home_object_id": home_id})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIsNone(response.json()["planted_date"])
        self.assertIsNone(response.json()["expected_harvest_date"])

    async def test_optional_dates_can_be_omitted_set_and_cleared(self):
        home_id = await self.create_home_object()
        for dates in ({}, {"planted_date": None, "expected_harvest_date": None}):
            response = await self.client.post("/api/plants/", json={"home_object_id": home_id, **dates})
            self.assertEqual(response.status_code, 201, response.text)
            plant = response.json()
            self.assertIsNone(plant["planted_date"])
            self.assertIsNone(plant["expected_harvest_date"])
            path = f"/api/plants/{plant['id']}"
            set_dates = {"planted_date": "2026-03-01", "expected_harvest_date": "2026-06-15"}
            self.assertEqual((await self.client.patch(path, json=set_dates)).status_code, 200)
            preserved = (await self.client.patch(path, json={"notes": "Keep dates"})).json()
            self.assertEqual(preserved["planted_date"], set_dates["planted_date"])
            cleared = await self.client.patch(path, json={"planted_date": None})
            self.assertEqual(cleared.status_code, 200, cleared.text)
            self.assertIsNone(cleared.json()["planted_date"])
            self.assertEqual(cleared.json()["expected_harvest_date"], set_dates["expected_harvest_date"])
            cleared = await self.client.patch(path, json={"expected_harvest_date": None})
            self.assertIsNone(cleared.json()["expected_harvest_date"])

    async def create_plant(self, home_id, **changes):
        response = await self.client.post("/api/plants/", json={**plant_payload(home_id), **changes})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def test_crud_partial_updates_clear_notes_and_metadata(self):
        home_id = await self.create_home_object()
        self.assertEqual((await self.client.get("/api/plants/")).json(), [])
        plant = await self.create_plant(home_id)
        path = f"/api/plants/{plant['id']}"
        self.assertEqual(str(UUID(plant["id"])), plant["id"])
        self.assertEqual(plant["home_object_id"], home_id)
        self.assertNotIn("definition_id", plant)
        self.assertEqual(plant["planted_date"], "2026-03-01")
        self.assertEqual(plant["expected_harvest_date"], "2026-06-15")
        self.assertIsNone(plant["notes"])
        self.assertEqual(plant["metadata"]["created_date"], plant["metadata"]["last_updated_date"])
        self.assertEqual((await self.client.get(path)).json(), plant)
        self.assertEqual((await self.client.get("/api/plants/")).json(), [plant])
        self.assertEqual((await self.client.patch(path, json={})).json(), plant)
        self.assertEqual((await self.client.patch(path, json={"notes": None})).json(), plant)
        new_home = await self.create_home_object("Greenhouse")
        for changes in (
            {"notes": "Water weekly"},
            {"planted_date": "2026-03-10"},
            {"expected_harvest_date": "2026-07-01"},
            {"home_object_id": new_home},
            {"notes": None},
        ):
            response = await self.client.patch(path, json=changes)
            self.assertEqual(response.status_code, 200, response.text)
            updated = response.json()
            self.assertEqual(updated["metadata"]["created_date"], plant["metadata"]["created_date"])
            self.assertGreater(updated["metadata"]["last_updated_date"], plant["metadata"]["last_updated_date"])
            self.assert_updated_record(updated, {**plant, **changes})
            self.assertEqual((await self.client.get(path)).json(), updated)
            plant = updated
        response = await self.client.delete(path)
        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual(response.content, b"")
        self.assertEqual((await self.client.get("/api/plants/")).json(), [])
        for method in ("get", "patch", "delete"):
            kwargs = {"json": {}} if method == "patch" else {}
            self.assertEqual((await getattr(self.client, method)(path, **kwargs)).status_code, 404)
        self.assertEqual((await self.client.get(f"/api/home-objects/{new_home}")).status_code, 200)

    async def test_invalid_references_roll_back_create_and_update(self):
        home_id = await self.create_home_object()
        plant = await self.create_plant(home_id, notes="Original")
        path = f"/api/plants/{plant['id']}"
        for field in ("home_object_id",):
            changes = {field: str(uuid4()), "notes": "Should not persist"}
            response = await self.client.post("/api/plants/", json={**plant_payload(home_id), **changes})
            self.assertEqual(response.status_code, 422, response.text)
            response = await self.client.patch(path, json=changes)
            self.assertEqual(response.status_code, 422, response.text)
            self.assertIn("not found", response.json()["detail"])
            self.assertEqual((await self.client.get(path)).json(), plant)
            self.assertEqual((await self.client.get("/api/plants/")).json(), [plant])

    async def test_multiple_plants_share_home_object_and_definition_is_owned_by_home_object(self):
        home_id = await self.create_home_object()
        definition = (await self.client.post("/api/home-object-definitions/", json={"name": "Basil"})).json()
        definition_id = definition["id"]
        response = await self.client.post(f"/api/home-objects/{home_id}/update", json={"definition_id": definition_id})
        self.assertEqual(response.status_code, 200, response.text)
        first = await self.create_plant(home_id, notes="First")
        second = await self.create_plant(home_id, notes="Second")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual((await self.client.get("/api/plants/")).json(), [first, second])
        response = await self.client.delete(f"/api/home-object-definitions/{definition_id}")
        self.assertEqual(response.status_code, 409, response.text)
        response = await self.client.post(f"/api/home-objects/{home_id}/update", json={"definition_id": None})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((await self.client.delete(f"/api/home-object-definitions/{definition_id}")).status_code, 204)
        self.assertEqual((await self.client.get("/api/plants/")).json(), [first, second])

    async def test_recursive_home_object_deletion_cascades_plants_only_for_removed_objects(self):
        parent = await self.create_home_object()
        child = await self.create_home_object("Child")
        survivor = await self.create_home_object("Survivor")
        response = await self.client.post(f"/api/home-objects/{parent}/update", json={"child_home_objects": [child]})
        self.assertEqual(response.status_code, 200, response.text)
        await self.create_plant(parent)
        await self.create_plant(child)
        surviving_plant = await self.create_plant(survivor)
        self.assertEqual((await self.client.delete(f"/api/home-objects/{parent}")).status_code, 204)
        self.assertEqual((await self.client.get("/api/plants/")).json(), [surviving_plant])

    async def test_migration_from_previous_schema_preserves_records_and_is_atomic(self):
        home_id = await self.create_home_object()
        before = (await self.client.get(f"/api/home-objects/{home_id}")).json()
        async with await storage._connect() as connection:
            await connection.execute("DROP TABLE plants; DELETE FROM versions WHERE version IN (12, 13);")
        migration = storage.migration_version_12

        async def fail(connection):
            await migration(connection)
            raise RuntimeError("plant migration failed")

        with patch.object(storage, "migration_version_12", fail):
            with self.assertRaisesRegex(RuntimeError, "plant migration failed"):
                await storage.initialize_database()
        async with await storage._connect() as connection:
            cursor = await connection.execute("SELECT to_regclass('plants') AS plants;")
            self.assertIsNone((await cursor.fetchone())["plants"])
            cursor = await connection.execute("SELECT version FROM versions WHERE version = 12;")
            self.assertIsNone(await cursor.fetchone())
        await storage.initialize_database()
        await storage.initialize_database()
        self.assertEqual((await self.client.get(f"/api/home-objects/{home_id}")).json(), before)
        async with await storage._connect() as connection:
            cursor = await connection.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'plants';"
            )
            self.assertNotIn("definition_id", [row["column_name"] for row in await cursor.fetchall()])
        await self.create_plant(home_id)
