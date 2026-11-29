from uuid import UUID, uuid4

import psycopg

from api_support import ApiTestCase, home_object_payload, storage


class HomeObjectsApiTests(ApiTestCase):
    async def test_duplicate_names_return_422_on_create_and_rename_without_mutation(self):
        original_id = await self.create_home_object("Existing")
        other_id = await self.create_home_object("Other")
        before = (await self.client.get("/api/home-objects/")).json()
        for path, payload in (
            ("/api/home-objects/", home_object_payload("Existing")),
            (f"/api/home-objects/{uuid4()}", home_object_payload("Existing")),
            (f"/api/home-objects/{other_id}/update", {"name": "Existing"}),
        ):
            response = await self.client.post(path, json=payload)
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(response.json(), {"detail": "Home object name already exists: Existing"})
            self.assertEqual((await self.client.get("/api/home-objects/")).json(), before)
        self.assertEqual((await self.client.get(f"/api/home-objects/{original_id}")).status_code, 200)

    async def test_delete_rolls_back_reference_cleanup_if_the_delete_fails(self):
        parent_id = await self.create_home_object("parent")
        object_id = await self.create_home_object("device home")
        child_id = await self.create_home_object("child")
        await self.client.post(f"/api/home-objects/{parent_id}/update", json={"child_home_objects": [object_id]})
        await self.client.post(f"/api/home-objects/{object_id}/update", json={"child_home_objects": [child_id]})
        await self.client.post("/api/devices/sensor")
        await self.client.post("/api/devices/sensor/provision", json={"mac_address": "mac", "home_object_id": object_id})
        before_objects = (await self.client.get("/api/home-objects/")).json()
        before_devices = (await self.client.get("/api/devices/")).json()
        async with await storage._connect() as connection:
            await connection.execute("""
                CREATE FUNCTION reject_delete() RETURNS trigger AS $$
                BEGIN RAISE EXCEPTION 'reject delete'; END;
                $$ LANGUAGE plpgsql;
                CREATE TRIGGER reject_delete BEFORE DELETE ON home_objects
                    FOR EACH ROW EXECUTE FUNCTION reject_delete();
            """)
        with self.assertRaises(psycopg.errors.RaiseException):
            await self.client.delete(f"/api/home-objects/{object_id}")
        self.assertEqual((await self.client.get("/api/home-objects/")).json(), before_objects)
        self.assertEqual((await self.client.get("/api/devices/")).json(), before_devices)

    async def test_delete_cascades_nested_shared_children_unlinks_parents_and_disconnects_devices(self):
        parent_id = await self.create_home_object("parent")
        object_id = await self.create_home_object("device home")
        child_id = await self.create_home_object("child")
        grandchild_id = await self.create_home_object("grandchild")
        unrelated_id = await self.create_home_object("unrelated")
        for id, children in (
            (parent_id, [object_id, child_id, unrelated_id]),
            (object_id, [child_id]), (child_id, [grandchild_id]),
        ):
            response = await self.client.post(f"/api/home-objects/{id}/update", json={"child_home_objects": children})
            self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((await self.client.post("/api/devices/sensor")).status_code, 200)
        self.assertEqual((await self.client.post("/api/devices/sensor/provision", json={
            "mac_address": "mac", "home_object_id": object_id,
        })).status_code, 200)
        self.assertEqual((await self.client.post("/api/devices/child-sensor")).status_code, 200)
        self.assertEqual((await self.client.post("/api/devices/child-sensor/provision", json={
            "mac_address": "child-mac", "home_object_id": grandchild_id,
        })).status_code, 200)
        response = await self.client.delete(f"/api/home-objects/{object_id}")
        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual(response.content, b"")
        self.assertEqual((await self.client.get(f"/api/home-objects/{object_id}")).status_code, 404)
        self.assertEqual((await self.client.get(f"/api/home-objects/{parent_id}")).json()["child_home_objects"], [unrelated_id])
        for deleted_id in (child_id, grandchild_id):
            self.assertEqual((await self.client.get(f"/api/home-objects/{deleted_id}")).status_code, 404)
        self.assertEqual((await self.client.get(f"/api/home-objects/{unrelated_id}")).status_code, 200)
        self.assertEqual((await self.client.get("/api/devices/sensor")).json()["device_status"], {"case": "UNPROVISIONED"})
        self.assertEqual((await self.client.get("/api/devices/child-sensor")).json()["device_status"], {"case": "UNPROVISIONED"})
        self.assertEqual((await self.client.delete(f"/api/home-objects/{object_id}")).status_code, 404)
        self.assertEqual((await self.client.delete("/api/home-objects/not-a-uuid")).status_code, 422)

    async def test_delete_cleans_tower_slots_and_cascades_owned_plants(self):
        parent = await self.create_home_object("tower")
        response = await self.client.post("/api/plant-towers/", json={
            "parent_home_object": parent,
            "sections": [{"color": "#FFB86B45", "plant_slots": [{"plants": []}, {"plants": []}]}],
        })
        self.assertEqual(response.status_code, 201, response.text)
        tower = response.json()
        plants_url = f"/api/plant-towers/{tower['id']}/sections/0/slots"
        plants = []
        for slot in range(2):
            plant = await self.create_plant_record(f"plant {slot}")
            response = await self.client.post(f"{plants_url}/{slot}/plants", json={"plant_id": plant["id"]})
            self.assertEqual(response.status_code, 201, response.text)
            plants.append(response.json())
        response = await self.client.delete(f"/api/home-objects/{plants[0]['home_object_id']}")
        self.assertEqual(response.status_code, 204, response.text)
        layout = (await self.client.get(f"/api/plant-towers/{tower['id']}")).json()["sections"]
        self.assertEqual(layout, [{
            "color": "#FFB86B45", "plant_slots": [{"plants": []}, {"plants": [plants[1]["id"]]}],
        }])
        self.assertEqual((await self.client.get(f"/api/home-objects/{parent}")).json()["child_home_objects"], [])
        response = await self.client.delete(f"/api/home-objects/{parent}")
        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual((await self.client.get("/api/plant-towers/")).json(), [])
        self.assertEqual((await self.client.get(f"/api/home-objects/{plants[1]['home_object_id']}")).status_code, 200)
        self.assertEqual((await self.client.get(f"/api/plants/{plants[1]['id']}")).status_code, 200)

    async def test_cascade_removes_descendant_from_surviving_tower_slots(self):
        ancestor = await self.create_home_object("ancestor")
        tower_parent = await self.create_home_object("surviving tower")
        tower = (await self.client.post("/api/plant-towers/", json={
            "parent_home_object": tower_parent, "sections": [{"plant_slots": [{"plants": []}]}],
        })).json()
        plant = await self.create_plant_record("shared plant")
        response = await self.client.post(
            f"/api/plant-towers/{tower['id']}/sections/0/slots/0/plants",
            json={"plant_id": plant["id"]},
        )
        self.assertEqual(response.status_code, 201, response.text)
        response = await self.client.post(f"/api/home-objects/{ancestor}/update", json={
            "child_home_objects": [plant["home_object_id"]],
        })
        self.assertEqual(response.status_code, 200, response.text)
        response = await self.client.delete(f"/api/home-objects/{ancestor}")
        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual((await self.client.get(f"/api/home-objects/{plant['home_object_id']}")).status_code, 404)
        self.assertEqual((await self.client.get(f"/api/home-objects/{tower_parent}")).json()["child_home_objects"], [])
        self.assertEqual((await self.client.get(f"/api/plant-towers/{tower['id']}")).json()["sections"], [
            {"color": None, "plant_slots": [{"plants": []}]},
        ])

    async def test_create_generated_id_and_read_back_all_fields(self):
        self.assertEqual((await self.client.get("/api/home-objects/")).json(), [])
        payload = home_object_payload()
        response = await self.client.post("/api/home-objects/", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json())
        response = await self.client.get("/api/home-objects/")
        self.assertEqual(response.status_code, 200)
        objects = response.json()
        self.assertEqual(len(objects), 1)
        created = objects[0]
        self.assertEqual(str(UUID(created["id"])), created["id"])
        self.assertIn("creation_date", created)
        for field, value in payload.items():
            self.assertEqual(created[field], value)
        response = await self.client.get(f"/api/home-objects/{created['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), created)

    async def test_update_each_field_preserves_identity_and_omitted_fields(self):
        object_id = await self.create_home_object()
        original = (await self.client.get(f"/api/home-objects/{object_id}")).json()
        expected = dict(original)
        for changes in (
            {"name": "renamed room"},
            {"tags": ["changed"]},
            {"user_data": {"new": "value"}},
            {"location": {"x": -10, "y": 20, "z": 30}},
            {"orientation": {"x": 0, "y": 1, "z": 0, "w": 0}},
        ):
            with self.subTest(changes=changes):
                response = await self.client.post(
                    f"/api/home-objects/{object_id}/update", json=changes
                )
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.json())
                expected.update(changes)
                self.assert_updated_record(
                    (await self.client.get(f"/api/home-objects/{object_id}")).json(),
                    expected,
                )
        self.assertEqual((await self.client.get("/api/home-objects/")).json(), [expected])

    async def test_empty_and_null_updates_are_noops_and_empty_collections_clear(self):
        object_id = await self.create_home_object()
        original = (await self.client.get(f"/api/home-objects/{object_id}")).json()
        for changes in ({}, dict.fromkeys(home_object_payload(), None)):
            response = await self.client.post(
                f"/api/home-objects/{object_id}/update", json=changes
            )
            self.assertEqual(response.status_code, 200)
            self.assert_updated_record(
                (await self.client.get(f"/api/home-objects/{object_id}")).json(), original
            )
        response = await self.client.post(
            f"/api/home-objects/{object_id}/update",
            json={"tags": [], "user_data": {}},
        )
        self.assertEqual(response.status_code, 200)
        original.update(tags=[], user_data={})
        self.assert_updated_record(
            (await self.client.get(f"/api/home-objects/{object_id}")).json(), original
        )

    async def test_duplicate_id_and_missing_object_errors_leave_data_unchanged(self):
        object_id = await self.create_home_object()
        original = (await self.client.get(f"/api/home-objects/{object_id}")).json()
        response = await self.client.post(
            f"/api/home-objects/{object_id}", json=home_object_payload("replacement")
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {
            "detail": f"Home object already exists: {object_id}",
        })
        missing_id = str(uuid4())
        for method, url, payload in (
            ("GET", f"/api/home-objects/{missing_id}", None),
            ("POST", f"/api/home-objects/{missing_id}/update", {"tags": []}),
        ):
            response = await self.client.request(method, url, json=payload)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json(), {
                "detail": f"Home object not found: {missing_id}",
            })
        self.assertEqual((await self.client.get("/api/home-objects/")).json(), [original])

    async def test_invalid_create_and_update_bodies_do_not_write(self):
        for payload in (
            {},
            {**home_object_payload(), "location": {"x": 0, "y": 0}},
            {**home_object_payload(), "orientation": {"w": "invalid"}},
            {**home_object_payload(), "user_data": []},
        ):
            with self.subTest(payload=payload):
                response = await self.client.post("/api/home-objects/", json=payload)
                self.assertEqual(response.status_code, 422)
                self.assertIn("detail", response.json())
        self.assertEqual((await self.client.get("/api/home-objects/")).json(), [])
        object_id = await self.create_home_object()
        original = (await self.client.get(f"/api/home-objects/{object_id}")).json()
        for payload in ({"location": {}}, {"tags": 123}, {"orientation": {"w": 1}}):
            response = await self.client.post(
                f"/api/home-objects/{object_id}/update", json=payload
            )
            self.assertEqual(response.status_code, 422)
        self.assertEqual((await self.client.get("/api/home-objects/")).json(), [original])
