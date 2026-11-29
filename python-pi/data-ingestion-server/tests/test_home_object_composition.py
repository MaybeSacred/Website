import asyncio
from uuid import uuid4

from api_support import ApiTestCase, home_object_payload, storage


class HomeObjectCompositionTests(ApiTestCase):
    async def update_children(self, id, children):
        return await self.client.post(
            f"/api/home-objects/{id}/update", json={"child_home_objects": children}
        )

    async def test_create_read_shared_children_replace_and_clear(self):
        child = await self.create_home_object("child")
        parent = str(uuid4())
        response = await self.client.post(f"/api/home-objects/{parent}", json={
            **home_object_payload("parent"), "child_home_objects": [child],
        })
        self.assertEqual(response.status_code, 200, response.text)
        other = await self.create_home_object("other parent")
        self.assertEqual((await self.update_children(other, [child])).status_code, 200)
        result = (await self.client.get(f"/api/home-objects/{parent}")).json()
        self.assertEqual(result["child_home_objects"], [child])
        self.assertEqual((await self.client.get(f"/api/home-objects/{child}")).json()["child_home_objects"], [])
        for changes in ({"name": "renamed"}, {"child_home_objects": None}):
            self.assertEqual((await self.client.post(
                f"/api/home-objects/{parent}/update", json=changes
            )).status_code, 200)
            self.assertEqual((await self.client.get(f"/api/home-objects/{parent}")).json()["child_home_objects"], [child])
        self.assertEqual((await self.update_children(parent, [other])).status_code, 200)
        self.assertEqual((await self.update_children(parent, [])).status_code, 200)
        self.assertEqual((await self.client.get(f"/api/home-objects/{parent}")).json()["child_home_objects"], [])

    async def test_rejects_missing_duplicates_self_links_and_indirect_cycles_without_writes(self):
        a, b, c = [await self.create_home_object(name) for name in ("a", "b", "c")]
        self.assertEqual((await self.update_children(a, [b])).status_code, 200)
        self.assertEqual((await self.update_children(b, [c])).status_code, 200)
        before = (await self.client.get("/api/home-objects/")).json()
        for children in ([c], [str(uuid4())], [a, a], [a]):
            response = await self.update_children(c, children)
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual((await self.client.get("/api/home-objects/")).json(), before)
        response = await self.update_children(c, ["not-a-guid"])
        self.assertEqual(response.status_code, 422)
        id = str(uuid4())
        response = await self.client.post(f"/api/home-objects/{id}", json={
            **home_object_payload("invalid"), "child_home_objects": [id],
        })
        self.assertEqual(response.status_code, 422)
        self.assertEqual((await self.client.get(f"/api/home-objects/{id}")).status_code, 404)
        for children in ([str(uuid4())], [a, a]):
            response = await self.client.post("/api/home-objects/", json={
                **home_object_payload("invalid generated"), "child_home_objects": children,
            })
            self.assertEqual(response.status_code, 422)
            self.assertEqual((await self.client.get("/api/home-objects/")).json(), before)

    async def test_concurrent_opposite_edges_cannot_create_a_cycle(self):
        a, b = [await self.create_home_object(name) for name in ("a", "b")]
        results = await asyncio.gather(self.update_children(a, [b]), self.update_children(b, [a]))
        self.assertEqual(sorted(response.status_code for response in results), [200, 422])
        records = (await self.client.get("/api/home-objects/")).json()
        self.assertEqual(sum(len(record["child_home_objects"]) for record in records), 1)

    async def test_migration_backfills_existing_objects_and_is_idempotent(self):
        id = await self.create_home_object()
        async with await storage._connect() as connection:
            await connection.execute("ALTER TABLE home_objects DROP COLUMN child_home_objects")
            await connection.execute("DELETE FROM versions WHERE version IN (3, 4)")
        await storage.initialize_database()
        await storage.initialize_database()
        self.assertEqual((await self.client.get(f"/api/home-objects/{id}")).json()["child_home_objects"], [])

    async def test_rename_migration_preserves_existing_links(self):
        child = await self.create_home_object("child")
        parent = await self.create_home_object("parent")
        self.assertEqual((await self.update_children(parent, [child])).status_code, 200)
        before = (await self.client.get(f"/api/home-objects/{parent}")).json()
        self.assertNotIn("sub_home_objects", before)
        async with await storage._connect() as connection:
            await connection.execute(
                "ALTER TABLE home_objects RENAME COLUMN child_home_objects TO sub_home_objects"
            )
            await connection.execute("DELETE FROM versions WHERE version = 4")
        await storage.initialize_database()
        await storage.initialize_database()
        self.assertEqual((await self.client.get(f"/api/home-objects/{parent}")).json(), before)
