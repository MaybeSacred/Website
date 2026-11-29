import unittest
from unittest.mock import AsyncMock, patch

from api_support import ApiTestCase, home_object_payload, storage


class HomeObjectTagsTests(ApiTestCase):
    async def test_tags_are_distinct_sorted_and_reflect_updates(self):
        response = await self.client.get("/api/home-objects/tags")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
        first = await self.create_home_object("first")
        second = await self.create_home_object("second")
        for id, tags in (
            (first, ["plant", "plant", "sensor"]),
            (second, ["sensor", "Grow light"]),
        ):
            self.assertEqual((await self.client.post(
                f"/api/home-objects/{id}/update", json={"tags": tags}
            )).status_code, 200)
        self.assertEqual((await self.client.get("/api/home-objects/tags")).json(),
                         ["Grow light", "plant", "sensor"])
        await self.client.post(f"/api/home-objects/{first}/update", json={"tags": []})
        self.assertEqual((await self.client.get("/api/home-objects/tags")).json(),
                         ["Grow light", "sensor"])
        await self.client.post(f"/api/home-objects/{second}/update", json={"tags": []})
        self.assertEqual((await self.client.get("/api/home-objects/tags")).json(), [])
        response = await self.client.post("/api/home-objects/", json={
            **home_object_payload("new"), "tags": ["new tag"],
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual((await self.client.get("/api/home-objects/tags")).json(), ["new tag"])


class TagQueryTests(unittest.IsolatedAsyncioTestCase):
    async def test_query_projects_only_unique_tags_in_database(self):
        connection = AsyncMock()
        connection.__aenter__.return_value = connection
        connection.execute.return_value.fetchall.return_value = [{"tag": "plant"}, {"tag": "sensor"}]
        with patch.object(storage, "_connect", AsyncMock(return_value=connection)):
            self.assertEqual(await storage.read_home_object_tags(), ["plant", "sensor"])
        connection.execute.assert_awaited_once()
        query = connection.execute.await_args.args[0]
        self.assertIn("SELECT DISTINCT tag", query)
        self.assertIn("jsonb_array_elements_text(tags)", query)
        self.assertIn("ORDER BY tag", query)

    async def test_database_errors_propagate(self):
        with patch.object(storage, "_connect", AsyncMock(side_effect=RuntimeError("offline"))):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                await storage.read_home_object_tags()
