from datetime import UTC, datetime
from uuid import UUID, uuid4

from psycopg import sql

from api_support import ApiTestCase, library_storage, storage


class MetadataTests(ApiTestCase):
    async def test_record_responses_and_all_table_updates(self):
        object_id = await self.create_home_object()
        tower = (await self.client.post("/api/plant-towers/", json={"parent_home_object": object_id})).json()
        definition = (await self.client.post("/api/home-object-definitions/", json={"name": "definition"})).json()
        group_id = str(uuid4())
        response = await self.client.post(f"/api/groups/{group_id}", json={
            "name": "group", "points": [
                {"x": 0, "y": 0, "z": 0}, {"x": 10, "y": 0, "z": 0},
                {"x": 0, "y": 10, "z": 0},
            ],
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual((await self.client.post("/api/devices/device")).status_code, 200)
        library = (await self.client.post("/api/libraries/", json={"name": "library"})).json()
        document = (await self.client.post(
            f"/api/libraries/{library['id']}/documents/", json={"name": "document"}
        )).json()
        plant = (await self.client.post("/api/plants/", json={
            "home_object_id": object_id,
            "planted_date": "2026-03-01", "expected_harvest_date": "2026-06-01",
        })).json()
        self.assertEqual((await self.client.post("/api/data-ingestion/heartbeat", json={
            "case": "HEARTBEAT", "mac_address": "mac", "ip_address": "127.0.0.1", "source_date": 1700000000,
        })).status_code, 200)
        for path in (
            f"/api/home-objects/{object_id}", "/api/home-objects/",
            f"/api/groups/{group_id}", "/api/groups/", "/api/devices/device", "/api/devices/",
            "/api/libraries/", f"/api/libraries/{library['id']}",
            f"/api/libraries/{library['id']}/documents/",
            f"/api/libraries/{library['id']}/documents/{document['id']}",
            "/api/data-ingestion/",
            "/api/plant-towers/", f"/api/plant-towers/{tower['id']}",
            "/api/home-object-definitions/", f"/api/home-object-definitions/{definition['id']}",
            "/api/plants/", f"/api/plants/{plant['id']}",
        ):
            response = await self.client.get(path)
            self.assertEqual(response.status_code, 200, response.text)
            records = response.json()
            if not isinstance(records, list):
                records = [records]
            for record in records:
                self.assertEqual(set(record["metadata"]), {"created_date", "last_updated_date"})
                self.assertEqual(record["metadata"]["created_date"], record["metadata"]["last_updated_date"])
        for table in ("home_objects", "groups", "devices", "libraries", "documents", "envelopes", "versions", "plant_towers", "home_object_definitions", "plants"):
            async with await storage._connect() as connection:
                cursor = await connection.execute(sql.SQL(
                    "SELECT created_date, last_updated_date FROM {}"
                ).format(sql.Identifier(table)))
                before = await cursor.fetchone()
                self.assertIsNotNone(before)
                if table == "versions":
                    change = sql.SQL("version = version + 100")
                elif table == "envelopes":
                    change = sql.SQL("temperature = 1")
                elif table == "plant_towers":
                    change = sql.SQL("""sections = '[{"plant_slots": []}]'::jsonb""")
                elif table == "plants":
                    change = sql.SQL("notes = 'updated'")
                else:
                    change = sql.SQL("name = name || ' updated'")
                cursor = await connection.execute(sql.SQL(
                    "UPDATE {} SET {}, created_date = now() + interval '1 day' "
                    "RETURNING created_date, last_updated_date"
                ).format(sql.Identifier(table), change))
                after = await cursor.fetchone()
                self.assertIsNotNone(after)
                assert before is not None and after is not None
                self.assertEqual(after["created_date"], before["created_date"])
                self.assertGreater(after["last_updated_date"], before["last_updated_date"])

    async def test_existing_rows_backfill_and_migration_runs_once(self):
        tables = ("home_objects", "groups", "devices", "libraries", "documents", "envelopes", "versions")
        async with await storage._connect() as connection:
            await connection.execute("DROP TABLE plants; ALTER TABLE home_objects DROP COLUMN definition_id; DROP TABLE home_object_definitions;")
            await connection.execute("DELETE FROM versions WHERE version IN (9, 10, 11, 12, 13)")
            await connection.execute("DROP TABLE plant_towers; DROP FUNCTION valid_plant_tower_sections(JSONB);")
            await connection.execute("DELETE FROM versions WHERE version = 8")
            for table in tables:
                await connection.execute(sql.SQL(
                    "DROP TRIGGER metadata_timestamps ON {}; "
                    "ALTER TABLE {} DROP COLUMN created_date, DROP COLUMN last_updated_date;"
                ).format(sql.Identifier(table), sql.Identifier(table)))
            await connection.execute("DROP FUNCTION maintain_metadata()")
            await connection.execute("DELETE FROM versions WHERE version = 2")
            date = datetime(2020, 1, 1, tzinfo=UTC)
            await connection.execute(
                "INSERT INTO libraries (id, name, creation_date) VALUES (%s, %s, %s)",
                (uuid4(), "existing", date),
            )
        await storage.initialize_database()
        await storage.initialize_database()
        async with await storage._connect() as connection:
            cursor = await connection.execute("SELECT * FROM libraries")
            row = await cursor.fetchone()
            assert row is not None
            self.assertEqual(row["created_date"], date)
            self.assertEqual(row["last_updated_date"], date)
            cursor = await connection.execute("SELECT version FROM versions ORDER BY version")
            self.assertEqual([row["version"] for row in await cursor.fetchall()], list(range(14)))

    async def test_library_and_document_update_responses_have_persisted_metadata(self):
        library = (await self.client.post("/api/libraries/", json={"name": "library"})).json()
        document = (await self.client.post(
            f"/api/libraries/{library['id']}/documents/", json={"name": "document"}
        )).json()
        for original, path in (
            (library, f"/api/libraries/{library['id']}"),
            (document, f"/api/libraries/{library['id']}/documents/{document['id']}"),
        ):
            updated = (await self.client.patch(path, json={"name": "renamed"})).json()
            self.assertEqual(updated["metadata"]["created_date"], original["metadata"]["created_date"])
            self.assertGreater(updated["metadata"]["last_updated_date"], original["metadata"]["last_updated_date"])
            fetched = (await self.client.get(path)).json()
            self.assertEqual(fetched["metadata"], updated["metadata"])
            unchanged = (await self.client.patch(path, json={})).json()
            self.assertEqual(unchanged["metadata"], updated["metadata"])
        before = (await self.client.get(
            f"/api/libraries/{library['id']}/documents/{document['id']}"
        )).json()
        updated_document = await library_storage.write_document_image(
            UUID(library["id"]), UUID(document["id"]), b"image bytes", "image/png",
            ocr_text="Recognized text",
        )
        assert updated_document is not None
        self.assertEqual(
            updated_document.metadata.created_date,
            datetime.fromisoformat(before["metadata"]["created_date"]),
        )
        self.assertGreater(
            updated_document.metadata.last_updated_date,
            datetime.fromisoformat(before["metadata"]["last_updated_date"]),
        )
