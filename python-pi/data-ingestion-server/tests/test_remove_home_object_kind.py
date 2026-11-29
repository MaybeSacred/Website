from api_support import ApiTestCase, storage


class RemoveHomeObjectKindTests(ApiTestCase):
    async def test_migration_preserves_kinds_as_tags_and_removes_column(self):
        ids = [await self.create_home_object(name) for name in ("custom", "duplicate", "general")]
        async with await storage._connect() as connection:
            await connection.execute(
                "ALTER TABLE home_objects ADD COLUMN kind TEXT NOT NULL DEFAULT 'general'"
            )
            await connection.execute("DELETE FROM versions WHERE version = 7")
            await connection.execute(
                "UPDATE home_objects SET kind = 'Grow light' WHERE id = %s", (ids[0],)
            )
            await connection.execute(
                "UPDATE home_objects SET kind = 'room' WHERE id = %s", (ids[1],)
            )
        before = [(await self.client.get(f"/api/home-objects/{id}")).json() for id in ids]
        await storage.initialize_database()
        await storage.initialize_database()
        for index, id in enumerate(ids):
            result = (await self.client.get(f"/api/home-objects/{id}")).json()
            self.assertNotIn("kind", result)
            expected = before[index]["tags"] + (["Grow light"] if index == 0 else [])
            self.assertEqual(result["tags"], expected)
            self.assertEqual(result["metadata"]["created_date"], before[index]["metadata"]["created_date"])
        async with await storage._connect() as connection:
            cursor = await connection.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'home_objects' "
                "AND column_name = 'kind'"
            )
            self.assertEqual(await cursor.fetchall(), [])

    async def test_kind_not_exposed_in_openapi_or_responses_and_tags_remain_editable(self):
        schemas = (await self.client.get("/api/openapi.json")).json()["components"]["schemas"]
        for name in ("HomeObjectCreationDto", "HomeObjectUpdateDto"):
            self.assertNotIn("kind", schemas[name]["properties"])
        id = await self.create_home_object()
        response = await self.client.post(f"/api/home-objects/{id}/update", json={"tags": ["plant", "Grow light"]})
        self.assertEqual(response.status_code, 200)
        result = (await self.client.get(f"/api/home-objects/{id}")).json()
        self.assertEqual(result["tags"], ["plant", "Grow light"])
        self.assertNotIn("kind", result)
