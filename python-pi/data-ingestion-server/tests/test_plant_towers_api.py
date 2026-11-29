import asyncio
import importlib
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from api_support import ApiTestCase, PACKAGE, app

tower_storage = importlib.import_module(f"{PACKAGE}.plant_tower_data")


def sections(ids=()):
    return [{"color": "#FFB86B45", "plant_slots": [{"plants": list(ids)}, {"plants": []}]}]


class PlantTowerApiValidationTests(unittest.TestCase):
    def test_invalid_requests_never_reach_storage(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        with patch.object(tower_storage, "create_plant_tower", AsyncMock()) as create:
            for layout in (
                sections() * 11,
                [{"plant_slots": [{"plants": []}] * 7}],
                [{"plant_slots": [{"plants": ["invalid"]}]}],
                [{"color": "red", "plant_slots": []}],
                [{"color": "#ffffff", "plant_slots": []}],
                None,
            ):
                self.assertEqual(client.post("/api/plant-towers/", json={
                    "parent_home_object": str(uuid4()), "sections": layout,
                }).status_code, 422)
            create.assert_not_awaited()
        url = f"/api/plant-towers/{uuid4()}/sections/0/slots/0/plants"
        with patch.object(tower_storage, "add_plant", AsyncMock()) as add:
            for body in ({}, {"plant_id": "invalid"}, {"plant_id": None},
                         {"plant_id": str(uuid4()), "name": "legacy"}):
                self.assertEqual(client.post(url, json=body).status_code, 422)
            add.assert_not_awaited()

    def test_storage_errors_propagate(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        with patch.object(tower_storage, "read_plant_towers", AsyncMock(side_effect=RuntimeError("offline"))):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                client.get("/api/plant-towers/")


class PlantTowerApiTests(ApiTestCase):
    async def test_empty_maximum_layout_colors_and_missing_routes(self):
        tower = await self.create_tower()
        path = self.url(tower)
        self.assertEqual(tower["metadata"]["created_date"], tower["metadata"]["last_updated_date"])
        layout = [{"color": "#800000ff", "plant_slots": [{"plants": []} for _ in range(6)]} for _ in range(10)]
        for replacement in (layout, [], [{"plant_slots": []}]):
            response = await self.client.patch(path, json={"sections": replacement})
            self.assertEqual(response.status_code, 200, response.text)
            saved = response.json()
            self.assertEqual(saved["metadata"]["created_date"], tower["metadata"]["created_date"])
            self.assertEqual((await self.client.get(path)).json(), saved)
            self.assertEqual((await self.client.get("/api/plant-towers/")).json(), [saved])
        self.assertEqual(saved["sections"], [{"color": None, "plant_slots": []}])
        self.assertEqual((await self.client.post("/api/plant-towers/", json={
            "parent_home_object": tower["parent_home_object"],
        })).status_code, 409)
        self.assertEqual((await self.client.post("/api/plant-towers/", json={
            "parent_home_object": str(uuid4()),
        })).status_code, 422)
        self.assertEqual((await self.client.delete(path)).status_code, 204)
        for method in ("get", "patch", "delete"):
            kwargs = {"json": {}} if method == "patch" else {}
            self.assertEqual((await getattr(self.client, method)(path, **kwargs)).status_code, 404)

    async def create_plant(self, name):
        home_id = await self.create_home_object(name)
        response = await self.client.post("/api/plants/", json={
            "home_object_id": home_id, "planted_date": "2026-03-01",
            "expected_harvest_date": "2026-06-01", "notes": name,
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def create_tower(self, ids=(), name="tower"):
        parent = await self.create_home_object(name)
        response = await self.client.post("/api/plant-towers/", json={
            "parent_home_object": parent, "sections": sections(ids),
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def url(self, tower):
        return f"/api/plant-towers/{tower['id']}"

    def slot(self, tower):
        return f"{self.url(tower)}/sections/0/slots/0/plants"

    async def snapshot(self):
        return [(await self.client.get(path)).json() for path in (
            "/api/plants/", "/api/home-objects/", "/api/plant-towers/",
        )]

    async def test_create_and_patch_validate_real_plant_ids_and_preserve_records(self):
        a = await self.create_plant("a")
        b = await self.create_plant("b")
        tower = await self.create_tower([a["id"]])
        self.assertEqual(tower["sections"], sections([a["id"]]))
        for invalid in (str(uuid4()), a["home_object_id"]):
            before = await self.snapshot()
            response = await self.client.post("/api/plant-towers/", json={
                "parent_home_object": b["home_object_id"], "sections": sections([invalid]),
            })
            self.assertEqual(response.status_code, 422, response.text)
            response = await self.client.patch(self.url(tower), json={"sections": sections([invalid])})
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(await self.snapshot(), before)
        layout = sections([b["id"]])
        layout[0]["color"] = None
        response = await self.client.patch(self.url(tower), json={"sections": layout})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["sections"], layout)
        self.assertEqual((await self.client.get("/api/plants/")).json(), [a, b])
        self.assertEqual((await self.client.get(f"/api/home-objects/{tower['parent_home_object']}")).json()["child_home_objects"], [])
        self.assertEqual((await self.client.patch(self.url(tower), json={})).json(), response.json())

    async def test_add_existing_remove_reassign_and_delete_never_delete_plants(self):
        plant = await self.create_plant("Basil")
        tower = await self.create_tower()
        before = (await self.snapshot())[:2]
        response = await self.client.post(self.slot(tower), json={"plant_id": plant["id"]})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json(), plant)
        response = await self.client.delete(f"{self.slot(tower)}/{plant['id']}")
        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual((await self.snapshot())[:2], before)
        self.assertEqual((await self.client.get(self.url(tower))).json()["sections"], sections())
        self.assertEqual((await self.client.delete(f"{self.slot(tower)}/{plant['id']}")).status_code, 404)
        await self.client.patch(self.url(tower), json={"sections": sections([plant["id"]])})
        await self.client.patch(self.url(tower), json={"sections": []})
        self.assertEqual((await self.snapshot())[:2], before)
        await self.client.patch(self.url(tower), json={"sections": sections([plant["id"]])})
        self.assertEqual((await self.client.delete(self.url(tower))).status_code, 204)
        self.assertEqual((await self.snapshot())[:2], before)
        other = await self.create_tower([plant["id"]], name="other tower")
        self.assertEqual(other["sections"], sections([plant["id"]]))

    async def test_duplicate_missing_and_wrong_slot_additions_do_not_mutate(self):
        plant = await self.create_plant("Basil")
        tower = await self.create_tower([plant["id"]])
        before = await self.snapshot()
        for plant_id in (plant["id"], plant["home_object_id"], str(uuid4())):
            response = await self.client.post(self.slot(tower), json={"plant_id": plant_id})
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(await self.snapshot(), before)
        response = await self.client.patch(self.url(tower), json={"sections": sections([plant["id"]] * 2)})
        self.assertEqual(response.status_code, 422)
        response = await self.client.post(
            f"{self.url(tower)}/sections/1/slots/0/plants", json={"plant_id": plant["id"]},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(await self.snapshot(), before)

    async def test_plant_delete_clears_all_towers_but_keeps_home_object(self):
        plant = await self.create_plant("Basil")
        towers = [await self.create_tower([plant["id"]], name=f"tower {i}") for i in range(2)]
        self.assertEqual((await self.client.delete(f"/api/plants/{plant['id']}")).status_code, 204)
        for tower in towers:
            self.assertEqual((await self.client.get(self.url(tower))).json()["sections"], sections())
        self.assertEqual((await self.client.get(f"/api/home-objects/{plant['home_object_id']}")).status_code, 200)

    async def test_concurrent_additions_and_deletion_leave_no_dangling_ids(self):
        plants = [await self.create_plant(f"plant {i}") for i in range(4)]
        tower = await self.create_tower()
        responses = await asyncio.gather(*[
            self.client.post(self.slot(tower), json={"plant_id": plant["id"]}) for plant in plants
        ])
        self.assertEqual([r.status_code for r in responses], [201] * 4)
        self.assertEqual(set((await self.client.get(self.url(tower))).json()["sections"][0]["plant_slots"][0]["plants"]),
                         {p["id"] for p in plants})
        plant = await self.create_plant("racing")
        added, deleted = await asyncio.gather(
            self.client.post(self.slot(tower), json={"plant_id": plant["id"]}),
            self.client.delete(f"/api/plants/{plant['id']}"),
        )
        self.assertIn(added.status_code, (201, 422))
        self.assertEqual(deleted.status_code, 204)
        self.assertNotIn(plant["id"], (await self.client.get(self.url(tower))).json()["sections"][0]["plant_slots"][0]["plants"])

    async def test_save_failure_rolls_back_association(self):
        plant = await self.create_plant("Basil")
        tower = await self.create_tower()
        before = await self.snapshot()
        save = tower_storage.save_sections

        async def failing_save(connection, record):
            await save(connection, record)
            raise psycopg.OperationalError("save failed")

        with patch.object(tower_storage, "save_sections", failing_save):
            with self.assertRaisesRegex(psycopg.OperationalError, "save failed"):
                await self.client.post(self.slot(tower), json={"plant_id": plant["id"]})
        self.assertEqual(await self.snapshot(), before)
