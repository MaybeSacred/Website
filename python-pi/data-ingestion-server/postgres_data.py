from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

import psycopg
from pandas import Timestamp
from psycopg.rows import dict_row
from psycopg import sql
from psycopg.types.json import Jsonb

from .domain.device import Device, ProvisionedDevice, UnprovisionedDevice
from .domain.group import Group
from .domain.metadata import Metadata
from .domain.home_object import HomeObject, InvalidHomeObjectComposition, InvalidHomeObjectDefinition, QuaternionDto, Vector3Dto
from .domain.plant_tower import PlantSlot, PlantTowerSection, plant_ids, sections_to_json
from .domain.sensor_data import Envelope, EnvironmentSensorDataDto, HeartbeatDataDto


def _postgres_dsn() -> str:
    dsn = os.getenv("POSTGRES_DSN")
    if not dsn:
        raise RuntimeError("POSTGRES_DSN must be set to enable PostgreSQL storage")
    return dsn


async def _connect() -> psycopg.AsyncConnection[dict[str, Any]]:
    return await psycopg.AsyncConnection[dict[str, Any]].connect(
        _postgres_dsn(), row_factory=dict_row
    )


def _as_datetime(value: datetime | int | float) -> datetime:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=UTC)
    normalized = value.to_pydatetime() if isinstance(value, Timestamp) else value
    if not isinstance(normalized, datetime):
        raise ValueError("A valid datetime is required")
    return normalized.replace(tzinfo=UTC) if normalized.tzinfo is None else normalized


async def initialize_database() -> None:
    async with await _connect() as connection:
        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS versions (
                version INTEGER PRIMARY KEY
            );
            """
        )
        await connection.execute("LOCK TABLE versions IN EXCLUSIVE MODE;")
        cursor = await connection.execute("SELECT version FROM versions;")
        applied_versions = {row["version"] for row in await cursor.fetchall()}
        for version, migration in enumerate((migration_version_0, migration_version_1, migration_version_2, migration_version_3, migration_version_4, migration_version_5, migration_version_6, migration_version_7, migration_version_8, migration_version_9, migration_version_10, migration_version_11, migration_version_12, migration_version_13)):
            if version not in applied_versions:
                await migration(connection)


async def migration_version_0(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS home_objects (
            id UUID PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            creation_date TIMESTAMPTZ NOT NULL,
            tags JSONB NOT NULL,
            user_data JSONB NOT NULL,
            location_x DOUBLE PRECISION NOT NULL,
            location_y DOUBLE PRECISION NOT NULL,
            location_z DOUBLE PRECISION NOT NULL,
            orientation_x DOUBLE PRECISION NOT NULL,
            orientation_y DOUBLE PRECISION NOT NULL,
            orientation_z DOUBLE PRECISION NOT NULL,
            orientation_w DOUBLE PRECISION NOT NULL
        );
        """
    )
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS devices (
            id UUID PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            creation_date TIMESTAMPTZ NOT NULL,
            status TEXT NOT NULL,
            mac_address TEXT,
            home_object_id UUID REFERENCES home_objects(id),
            CHECK (
                (status = 'UNPROVISIONED'
                    AND mac_address IS NULL AND home_object_id IS NULL)
                OR (status = 'PROVISIONED'
                    AND mac_address IS NOT NULL AND home_object_id IS NOT NULL)
            )
        );
        """
    )
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS groups (
            id UUID PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            creation_date TIMESTAMPTZ NOT NULL,
            points JSONB NOT NULL
        );
        """
    )
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS envelopes (
            id UUID PRIMARY KEY,
            recorded_at TIMESTAMPTZ NOT NULL,
            event_type TEXT NOT NULL,
            mac_address TEXT NOT NULL,
            ip_address TEXT,
            source_date TIMESTAMPTZ NOT NULL,
            cpu_temperature DOUBLE PRECISION,
            temperature DOUBLE PRECISION,
            distance DOUBLE PRECISION,
            humidity DOUBLE PRECISION,
            lux DOUBLE PRECISION,
            pressure DOUBLE PRECISION,
            uv INTEGER,
            gas DOUBLE PRECISION,
            water_depth_raw INTEGER,
            moisture_percent DOUBLE PRECISION
        );
        """
    )
    await connection.execute(
        """
        CREATE INDEX IF NOT EXISTS envelopes_device_event_time_idx
        ON envelopes (mac_address, event_type, recorded_at);
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (0);")


async def migration_version_1(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        CREATE TABLE libraries (
            id UUID PRIMARY KEY,
            name TEXT NOT NULL CHECK (length(btrim(name)) > 0),
            creation_date TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE documents (
            id UUID PRIMARY KEY,
            library_id UUID NOT NULL REFERENCES libraries(id) ON DELETE CASCADE,
            name TEXT NOT NULL CHECK (length(btrim(name)) > 0),
            creation_date TIMESTAMPTZ NOT NULL DEFAULT now(),
            description TEXT,
            ocr_text TEXT,
            image BYTEA,
            image_media_type TEXT,
            CHECK ((image IS NULL) = (image_media_type IS NULL))
        );
        CREATE INDEX documents_library_idx ON documents (library_id, creation_date, id);
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (1);")


async def migration_version_2(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        CREATE FUNCTION maintain_metadata() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                NEW.last_updated_date := NEW.created_date;
            ELSE
                NEW.created_date := OLD.created_date;
                IF NEW IS DISTINCT FROM OLD THEN
                    NEW.last_updated_date := clock_timestamp();
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table, original_date in (
        ("home_objects", "creation_date"), ("devices", "creation_date"),
        ("groups", "creation_date"), ("envelopes", "recorded_at"),
        ("libraries", "creation_date"), ("documents", "creation_date"),
        ("versions", None),
    ):
        await connection.execute(sql.SQL(
            "ALTER TABLE {} ADD COLUMN created_date TIMESTAMPTZ, "
            "ADD COLUMN last_updated_date TIMESTAMPTZ;"
        ).format(sql.Identifier(table)))
        source = sql.Identifier(original_date) if original_date else sql.SQL("now()")
        await connection.execute(sql.SQL(
            "UPDATE {} SET created_date = {}, last_updated_date = {};"
        ).format(sql.Identifier(table), source, source))
        await connection.execute(sql.SQL(
            "ALTER TABLE {} ALTER COLUMN created_date SET NOT NULL, "
            "ALTER COLUMN created_date SET DEFAULT now(), "
            "ALTER COLUMN last_updated_date SET NOT NULL, "
            "ALTER COLUMN last_updated_date SET DEFAULT now();"
        ).format(sql.Identifier(table)))
        await connection.execute(sql.SQL(
            "CREATE TRIGGER metadata_timestamps BEFORE INSERT OR UPDATE ON {} "
            "FOR EACH ROW EXECUTE FUNCTION maintain_metadata();"
        ).format(sql.Identifier(table)))
    await connection.execute("INSERT INTO versions (version) VALUES (2);")


def map_row_to_metadata(row: dict[str, Any]) -> Metadata:
    return Metadata(
        _as_datetime(row["created_date"]).astimezone(UTC),
        _as_datetime(row["last_updated_date"]).astimezone(UTC),
    )


async def migration_version_3(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        "ALTER TABLE home_objects ADD COLUMN sub_home_objects UUID[] NOT NULL DEFAULT '{}';"
    )
    await connection.execute("INSERT INTO versions (version) VALUES (3);")

async def migration_version_4(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        "ALTER TABLE home_objects RENAME COLUMN sub_home_objects TO child_home_objects;"
    )
    await connection.execute("INSERT INTO versions (version) VALUES (4);")


async def migration_version_5(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        ALTER TABLE home_objects ADD COLUMN kind TEXT NOT NULL DEFAULT 'general'
        CHECK (kind IN ('device', 'planter tower', 'plant tier', 'plant', 'general'));
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (5);")


async def migration_version_6(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        ALTER TABLE home_objects DROP CONSTRAINT home_objects_kind_check;
        ALTER TABLE home_objects ADD CONSTRAINT home_objects_kind_check
            CHECK (length(btrim(kind)) > 0);
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (6);")


async def migration_version_7(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        UPDATE home_objects SET tags = tags || jsonb_build_array(kind)
        WHERE kind <> 'general' AND NOT (tags ? kind);
        ALTER TABLE home_objects DROP COLUMN kind;
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (7);")


async def migration_version_8(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        CREATE FUNCTION valid_plant_tower_sections(sections JSONB) RETURNS boolean AS $$
        DECLARE
            section JSONB;
            slot JSONB;
            plant JSONB;
            seen TEXT[] := '{}';
        BEGIN
            IF jsonb_typeof(sections) IS DISTINCT FROM 'array' THEN RETURN false; END IF;
            IF jsonb_array_length(sections) > 10 THEN RETURN false; END IF;
            FOR section IN SELECT value FROM jsonb_array_elements(sections) LOOP
                IF jsonb_typeof(section) IS DISTINCT FROM 'object'
                    OR jsonb_typeof(section->'plant_slots') IS DISTINCT FROM 'array'
                    THEN RETURN false; END IF;
                IF jsonb_array_length(section->'plant_slots') > 6 THEN RETURN false; END IF;
                FOR slot IN SELECT value FROM jsonb_array_elements(section->'plant_slots') LOOP
                    IF jsonb_typeof(slot) IS DISTINCT FROM 'object'
                        OR jsonb_typeof(slot->'plants') IS DISTINCT FROM 'array'
                        THEN RETURN false; END IF;
                    FOR plant IN SELECT value FROM jsonb_array_elements(slot->'plants') LOOP
                        IF jsonb_typeof(plant) IS DISTINCT FROM 'string'
                            OR (plant #>> '{}') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                            OR (plant #>> '{}') = ANY(seen)
                            THEN RETURN false; END IF;
                        seen := array_append(seen, plant #>> '{}');
                    END LOOP;
                END LOOP;
            END LOOP;
            RETURN true;
        END;
        $$ LANGUAGE plpgsql IMMUTABLE;
        CREATE TABLE plant_towers (
            id UUID PRIMARY KEY,
            parent_home_object UUID NOT NULL UNIQUE REFERENCES home_objects(id),
            sections JSONB NOT NULL DEFAULT '[]' CHECK (valid_plant_tower_sections(sections)),
            created_date TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_updated_date TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TRIGGER metadata_timestamps BEFORE INSERT OR UPDATE ON plant_towers
            FOR EACH ROW EXECUTE FUNCTION maintain_metadata();
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (8);")


async def migration_version_9(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        CREATE TABLE home_object_definitions (
            id UUID PRIMARY KEY,
            name TEXT NOT NULL CHECK (length(btrim(name)) > 0),
            descriptive_image TEXT,
            urls JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(urls) = 'array'),
            description TEXT,
            symbol JSONB,
            created_date TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_updated_date TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (
                symbol IS NULL OR (
                    jsonb_typeof(symbol) = 'object' AND (
                        (symbol->>'type' IN ('square', 'circle', 'star')
                            AND jsonb_typeof(symbol->'color') = 'string'
                            AND symbol->>'color' ~ '^#[0-9a-fA-F]{8}$')
                        OR (symbol->>'type' = 'image'
                            AND jsonb_typeof(symbol->'image') = 'string'
                            AND length(symbol->>'image') > 0)
                    )
                ) IS TRUE
            )
        );
        CREATE TRIGGER metadata_timestamps BEFORE INSERT OR UPDATE ON home_object_definitions
            FOR EACH ROW EXECUTE FUNCTION maintain_metadata();
        ALTER TABLE home_objects ADD COLUMN definition_id UUID
            REFERENCES home_object_definitions(id);
        CREATE INDEX home_objects_definition_idx ON home_objects (definition_id);
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (9);")


async def migration_version_10(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        ALTER TABLE home_object_definitions ADD COLUMN symbol_image BYTEA,
            ADD COLUMN symbol_image_media_type TEXT,
            ADD CONSTRAINT symbol_image_pair CHECK ((symbol_image IS NULL) = (symbol_image_media_type IS NULL));
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (10);")


async def migration_version_11(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        ALTER TABLE home_object_definitions ADD COLUMN descriptive_image_data BYTEA,
            ADD COLUMN descriptive_image_media_type TEXT,
            ADD CONSTRAINT descriptive_image_pair
                CHECK ((descriptive_image_data IS NULL) = (descriptive_image_media_type IS NULL));
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (11);")


async def migration_version_12(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        """
        CREATE TABLE plants (
            id UUID PRIMARY KEY,
            home_object_id UUID NOT NULL REFERENCES home_objects(id) ON DELETE CASCADE,
            planted_date DATE NOT NULL,
            expected_harvest_date DATE NOT NULL,
            notes TEXT,
            created_date TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_updated_date TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX plants_home_object_idx ON plants (home_object_id);
        CREATE TRIGGER metadata_timestamps BEFORE INSERT OR UPDATE ON plants
            FOR EACH ROW EXECUTE FUNCTION maintain_metadata();
        """
    )
    await connection.execute("INSERT INTO versions (version) VALUES (12);")


async def migration_version_13(connection: psycopg.AsyncConnection[dict[str, Any]]) -> None:
    await connection.execute(
        "ALTER TABLE plants ALTER COLUMN planted_date DROP NOT NULL, "
        "ALTER COLUMN expected_harvest_date DROP NOT NULL;"
    )
    await connection.execute("INSERT INTO versions (version) VALUES (13);")


def map_tower_sections(sections: list[dict[str, Any]]) -> list[PlantTowerSection]:
    return [
        PlantTowerSection(
            [PlantSlot([UUID(plant) for plant in slot["plants"]]) for slot in section["plant_slots"]],
            color=section.get("color"),
        )
        for section in sections
    ]


async def validate_home_object_composition(
    connection: psycopg.AsyncConnection[dict[str, Any]], home_object: HomeObject,
) -> None:
    children = home_object.child_home_objects
    if len(set(children)) != len(children):
        raise InvalidHomeObjectComposition("Sub-home object references must be unique")
    if home_object.id in children:
        raise InvalidHomeObjectComposition("A home object cannot reference itself")
    cursor = await connection.execute("SELECT id, child_home_objects FROM home_objects;")
    graph = {row["id"]: row["child_home_objects"] for row in await cursor.fetchall()}
    missing = set(children) - graph.keys()
    if missing:
        raise InvalidHomeObjectComposition(
            f"Sub-home objects not found: {', '.join(sorted(str(id) for id in missing))}"
        )
    graph[home_object.id] = children
    visited: set[UUID] = set()
    pending = list(children)
    while pending:
        id = pending.pop()
        if id == home_object.id:
            raise InvalidHomeObjectComposition("Home object composition must be directed and acyclic")
        if id not in visited:
            visited.add(id)
            pending.extend(graph[id])


async def write_home_object(home_object: HomeObject) -> None:
    async with await _connect() as connection:
        await connection.execute("LOCK TABLE home_objects IN SHARE ROW EXCLUSIVE MODE;")
        await write_home_object_on_connection(connection, home_object)


async def write_home_object_on_connection(
    connection: psycopg.AsyncConnection[dict[str, Any]], home_object: HomeObject,
) -> None:
    await validate_home_object_composition(connection, home_object)
    if home_object.definition_id is not None:
        cursor = await connection.execute(
            "SELECT id FROM home_object_definitions WHERE id = %s FOR KEY SHARE;",
            (home_object.definition_id,),
        )
        if await cursor.fetchone() is None:
            raise InvalidHomeObjectDefinition(f"Home object definition not found: {home_object.definition_id}")
    await connection.execute(
        """
        INSERT INTO home_objects (
            id, name, creation_date, created_date, tags, user_data, child_home_objects, definition_id,
            location_x, location_y, location_z,
            orientation_x, orientation_y, orientation_z, orientation_w
        ) VALUES (
            %(id)s, %(name)s, %(creation_date)s, %(created_date)s, %(tags)s, %(user_data)s, %(child_home_objects)s, %(definition_id)s,
            %(location_x)s, %(location_y)s, %(location_z)s,
            %(orientation_x)s, %(orientation_y)s, %(orientation_z)s,
            %(orientation_w)s
        )
        ON CONFLICT (id) DO UPDATE SET
            name = EXCLUDED.name,
            creation_date = EXCLUDED.creation_date,
            tags = EXCLUDED.tags,
            user_data = EXCLUDED.user_data,
            child_home_objects = EXCLUDED.child_home_objects,
            definition_id = EXCLUDED.definition_id,
            location_x = EXCLUDED.location_x,
            location_y = EXCLUDED.location_y,
            location_z = EXCLUDED.location_z,
            orientation_x = EXCLUDED.orientation_x,
            orientation_y = EXCLUDED.orientation_y,
            orientation_z = EXCLUDED.orientation_z,
            orientation_w = EXCLUDED.orientation_w;
        """,
        {
            "id": home_object.id,
            "name": home_object.name,
            "creation_date": _as_datetime(home_object.creation_date),
            "created_date": _as_datetime(home_object.metadata.created_date),
            "tags": Jsonb(home_object.tags),
            "user_data": Jsonb(home_object.user_data),
            "child_home_objects": home_object.child_home_objects,
            "definition_id": home_object.definition_id,
            "location_x": home_object.location.x,
            "location_y": home_object.location.y,
            "location_z": home_object.location.z,
            "orientation_x": home_object.orientation.x,
            "orientation_y": home_object.orientation.y,
            "orientation_z": home_object.orientation.z,
            "orientation_w": home_object.orientation.w,
        },
    )


def map_row_to_home_object(row: dict[str, Any]) -> HomeObject:
    creation_date = Timestamp(row["creation_date"])
    if not isinstance(creation_date, Timestamp):
        raise ValueError("A valid home object creation date is required")
    return HomeObject(
        id=row["id"],
        name=row["name"],
        creation_date=creation_date,
        tags=row["tags"],
        user_data=row["user_data"],
        location=Vector3Dto(
            row["location_x"], row["location_y"], row["location_z"]
        ),
        orientation=QuaternionDto(
            row["orientation_x"],
            row["orientation_y"],
            row["orientation_z"],
            row["orientation_w"],
        ),
        metadata=map_row_to_metadata(row),
        child_home_objects=row["child_home_objects"],
        definition_id=row["definition_id"],
    )


async def delete_home_object(id: UUID) -> bool:
    async with await _connect() as connection:
        await connection.execute("LOCK TABLE home_objects IN SHARE ROW EXCLUSIVE MODE;")
        cursor = await connection.execute(
            """
            WITH RECURSIVE descendants AS (
                SELECT id, child_home_objects FROM home_objects WHERE id = %s
                UNION
                SELECT child.id, child.child_home_objects
                FROM home_objects child
                JOIN descendants parent ON child.id = ANY(parent.child_home_objects)
            )
            SELECT id FROM descendants;
            """, (id,),
        )
        removed = [row["id"] for row in await cursor.fetchall()]
        if not removed:
            return False
        await connection.execute("LOCK TABLE plants IN SHARE ROW EXCLUSIVE MODE;")
        cursor = await connection.execute(
            "SELECT id FROM plants WHERE home_object_id = ANY(%s::uuid[]);", (removed,),
        )
        removed_ids = {row["id"] for row in await cursor.fetchall()}
        await connection.execute(
            "UPDATE devices SET status = 'UNPROVISIONED', mac_address = NULL, home_object_id = NULL "
            "WHERE home_object_id = ANY(%s::uuid[]);", (removed,),
        )
        await connection.execute(
            "DELETE FROM plant_towers WHERE parent_home_object = ANY(%s::uuid[]);", (removed,),
        )
        cursor = await connection.execute(
            "SELECT id, sections FROM plant_towers;",
        )
        for row in await cursor.fetchall():
            sections = map_tower_sections(row["sections"])
            if not removed_ids.intersection(plant_ids(sections)):
                continue
            for section in sections:
                for slot in section.plant_slots:
                    slot.plants = [plant for plant in slot.plants if plant not in removed_ids]
            await connection.execute(
                "UPDATE plant_towers SET sections = %s WHERE id = %s;",
                (Jsonb(sections_to_json(sections)), row["id"]),
            )
        await connection.execute(
            "UPDATE home_objects SET child_home_objects = ARRAY("
            "SELECT child FROM unnest(child_home_objects) AS child WHERE NOT (child = ANY(%s::uuid[]))) "
            "WHERE child_home_objects && %s::uuid[] AND NOT (id = ANY(%s::uuid[]));",
            (removed, removed, removed),
        )
        await connection.execute("DELETE FROM home_objects WHERE id = ANY(%s::uuid[]);", (removed,))
        return True


async def read_home_object_tags() -> list[str]:
    async with await _connect() as connection:
        cursor = await connection.execute(
            """
            SELECT DISTINCT tag
            FROM home_objects
            CROSS JOIN LATERAL jsonb_array_elements_text(tags) AS tags_in_use(tag)
            ORDER BY tag;
            """
        )
        return [row["tag"] for row in await cursor.fetchall()]


async def read_home_objects() -> list[HomeObject]:
    async with await _connect() as connection:
        cursor = await connection.execute(
            "SELECT * FROM home_objects ORDER BY creation_date, id;"
        )
        rows = await cursor.fetchall()
    return [map_row_to_home_object(row) for row in rows]


async def read_home_object(id: UUID) -> HomeObject | None:
    async with await _connect() as connection:
        cursor = await connection.execute(
            "SELECT * FROM home_objects WHERE id = %(id)s;",
            {"id": id},
        )
        row = await cursor.fetchone()
    return map_row_to_home_object(row) if row is not None else None


async def write_group(group: Group) -> None:
    async with await _connect() as connection:
        await connection.execute(
            """
            INSERT INTO groups (id, name, creation_date, created_date, points)
            VALUES (%(id)s, %(name)s, %(creation_date)s, %(created_date)s, %(points)s)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name,
                creation_date = EXCLUDED.creation_date,
                points = EXCLUDED.points;
            """,
            {
                "id": group.id,
                "name": group.name,
                "creation_date": _as_datetime(group.creation_date),
                "created_date": _as_datetime(group.metadata.created_date),
                "points": Jsonb([
                    {"x": point.x, "y": point.y, "z": point.z}
                    for point in group.points
                ]),
            },
        )


def map_row_to_group(row: dict[str, Any]) -> Group:
    creation_date = Timestamp(row["creation_date"])
    if not isinstance(creation_date, Timestamp):
        raise ValueError("A valid group creation date is required")
    return Group(
        id=row["id"],
        name=row["name"],
        creation_date=creation_date,
        points=[
            Vector3Dto(point["x"], point["y"], point["z"])
            for point in row["points"]
        ],
        metadata=map_row_to_metadata(row),
    )


async def read_groups() -> list[Group]:
    async with await _connect() as connection:
        cursor = await connection.execute(
            "SELECT * FROM groups ORDER BY creation_date, id;"
        )
        rows = await cursor.fetchall()
    return [map_row_to_group(row) for row in rows]


async def read_group(id: UUID) -> Group | None:
    async with await _connect() as connection:
        cursor = await connection.execute(
            "SELECT * FROM groups WHERE id = %(id)s;",
            {"id": id},
        )
        row = await cursor.fetchone()
    return map_row_to_group(row) if row is not None else None


async def delete_group(id: UUID) -> bool:
    async with await _connect() as connection:
        cursor = await connection.execute(
            "DELETE FROM groups WHERE id = %(id)s;",
            {"id": id},
        )
    return cursor.rowcount > 0


async def write_device(device: Device) -> None:
    status = device.device_status
    async with await _connect() as connection:
        await connection.execute(
            """
            INSERT INTO devices (
                id, name, creation_date, created_date, status, mac_address, home_object_id
            ) VALUES (
                %(id)s, %(name)s, %(creation_date)s, %(created_date)s, %(status)s,
                %(mac_address)s, %(home_object_id)s
            )
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name,
                status = EXCLUDED.status,
                mac_address = EXCLUDED.mac_address,
                home_object_id = EXCLUDED.home_object_id;
            """,
            {
                "id": device.id,
                "name": device.name,
                "creation_date": _as_datetime(device.creation_date),
                "created_date": _as_datetime(device.metadata.created_date),
                "status": status.case,
                "mac_address": status.mac_address if isinstance(status, ProvisionedDevice) else None,
                "home_object_id": status.home_object_id if isinstance(status, ProvisionedDevice) else None,
            },
        )


def map_row_to_device(row: dict[str, Any]) -> Device:
    status: ProvisionedDevice | UnprovisionedDevice
    if row["status"] == "PROVISIONED":
        status = ProvisionedDevice(
            'PROVISIONED', row["mac_address"], row["home_object_id"]
        )
    elif row["status"] == "UNPROVISIONED":
        status = UnprovisionedDevice('UNPROVISIONED')
    else:
        raise ValueError(f"Unknown device status: {row['status']}")
    return Device(row["id"], row["name"], row["creation_date"], status, metadata=map_row_to_metadata(row))


async def read_devices() -> list[Device]:
    async with await _connect() as connection:
        cursor = await connection.execute(
            "SELECT * FROM devices ORDER BY creation_date, id;"
        )
        rows = await cursor.fetchall()
    return [map_row_to_device(row) for row in rows]


async def read_device(name: str) -> Device | None:
    async with await _connect() as connection:
        cursor = await connection.execute(
            "SELECT * FROM devices WHERE name = %s;", (name,)
        )
        row = await cursor.fetchone()
    return map_row_to_device(row) if row is not None else None


async def write_envelope(envelope: Envelope) -> None:
    data = envelope.data
    values: dict[str, Any] = {
        "id": envelope.id,
        "recorded_at": _as_datetime(envelope.date),
        "created_date": _as_datetime(envelope.metadata.created_date),
        "event_type": data.case,
        "mac_address": data.mac_address,
        "ip_address": getattr(data, "ip_address", None),
        "source_date": _as_datetime(data.source_date),
    }
    for field in (
        "cpu_temperature", "temperature", "distance", "humidity", "lux",
        "pressure", "uv", "gas", "water_depth_raw", "moisture_percent",
    ):
        values[field] = getattr(data, field, None)

    async with await _connect() as connection:
        await connection.execute(
            """
            INSERT INTO envelopes (
                id, recorded_at, created_date, event_type, mac_address, ip_address, source_date,
                cpu_temperature, temperature, distance, humidity, lux, pressure,
                uv, gas, water_depth_raw, moisture_percent
            ) VALUES (
                %(id)s, %(recorded_at)s, %(created_date)s, %(event_type)s, %(mac_address)s,
                %(ip_address)s, %(source_date)s, %(cpu_temperature)s,
                %(temperature)s, %(distance)s, %(humidity)s, %(lux)s,
                %(pressure)s, %(uv)s, %(gas)s, %(water_depth_raw)s,
                %(moisture_percent)s
            )
            ON CONFLICT (id) DO UPDATE SET
                recorded_at = EXCLUDED.recorded_at,
                event_type = EXCLUDED.event_type,
                mac_address = EXCLUDED.mac_address,
                ip_address = EXCLUDED.ip_address,
                source_date = EXCLUDED.source_date,
                cpu_temperature = EXCLUDED.cpu_temperature,
                temperature = EXCLUDED.temperature,
                distance = EXCLUDED.distance,
                humidity = EXCLUDED.humidity,
                lux = EXCLUDED.lux,
                pressure = EXCLUDED.pressure,
                uv = EXCLUDED.uv,
                gas = EXCLUDED.gas,
                water_depth_raw = EXCLUDED.water_depth_raw,
                moisture_percent = EXCLUDED.moisture_percent;
            """,
            values,
        )


async def read_envelopes(
    mac_address: str | None = None,
    *,
    min_hours_ago: int | None = None,
    max_hours_ago: int | None = None,
    event_type: Literal['ENVIRONMENT_SENSOR', 'HEARTBEAT'] | None = None,
) -> list[Envelope]:
    conditions: list[sql.SQL] = []
    parameters: dict[str, Any] = {}
    if mac_address is not None:
        conditions.append(sql.SQL("mac_address = %(mac_address)s"))
        parameters["mac_address"] = mac_address
    if event_type is not None:
        conditions.append(sql.SQL("event_type = %(event_type)s"))
        parameters["event_type"] = event_type
    if max_hours_ago is not None:
        conditions.append(sql.SQL("recorded_at >= now() - %(max_age)s"))
        parameters["max_age"] = timedelta(hours=max_hours_ago)
    if min_hours_ago is not None:
        conditions.append(sql.SQL("recorded_at <= now() - %(min_age)s"))
        parameters["min_age"] = timedelta(hours=min_hours_ago)
    where = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("")
    async with await _connect() as connection:
        cursor = await connection.execute(
            sql.SQL("SELECT * FROM envelopes") + where + sql.SQL(" ORDER BY recorded_at, id;"),
            parameters,
        )
        rows = await cursor.fetchall()

    envelopes: list[Envelope] = []
    for row in rows:
        data: EnvironmentSensorDataDto | HeartbeatDataDto
        if row["event_type"] == "ENVIRONMENT_SENSOR":
            data = EnvironmentSensorDataDto(
                case="ENVIRONMENT_SENSOR",
                mac_address=row["mac_address"],
                source_date=row["source_date"],
                cpu_temperature=row["cpu_temperature"],
                temperature=row["temperature"],
                distance=row["distance"],
                humidity=row["humidity"],
                lux=row["lux"],
                pressure=row["pressure"],
                uv=row["uv"],
                gas=row["gas"],
                water_depth_raw=row["water_depth_raw"],
                moisture_percent=row["moisture_percent"],
            )
        elif row["event_type"] == "HEARTBEAT":
            data = HeartbeatDataDto(
                case="HEARTBEAT",
                mac_address=row["mac_address"],
                ip_address=row["ip_address"],
                source_date=row["source_date"],
            )
        else:
            raise ValueError(f"Unknown envelope event type: {row['event_type']}")
        envelopes.append(
            Envelope(id=row["id"], date=row["recorded_at"], data=data, metadata=map_row_to_metadata(row))
        )
    return envelopes


async def delete_envelopes_before(before: datetime) -> None:
    async with await _connect() as connection:
        await connection.execute(
            "DELETE FROM envelopes WHERE recorded_at < %s;",
            (_as_datetime(before),),
        )
