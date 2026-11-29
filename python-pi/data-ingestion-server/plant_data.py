from dataclasses import asdict
from typing import Any, NoReturn
from uuid import UUID, uuid4

import psycopg
from psycopg import sql

from . import postgres_data as storage
from .domain.plant import InvalidPlantReference, Plant, PlantCreationDto, PlantUpdateDto
from .domain.plant_tower import plant_ids, sections_to_json
from psycopg.types.json import Jsonb

PLANT_COLUMNS = (
    "id, home_object_id, planted_date, expected_harvest_date, notes, "
    "created_date, last_updated_date"
)


def map_row_to_plant(row: dict[str, Any]) -> Plant:
    return Plant(
        id=row["id"], home_object_id=row["home_object_id"],
        planted_date=row["planted_date"], expected_harvest_date=row["expected_harvest_date"],
        notes=row["notes"], metadata=storage.map_row_to_metadata(row),
    )


def raise_reference_error(error: psycopg.errors.ForeignKeyViolation) -> NoReturn:
    if error.diag.constraint_name == "plants_home_object_id_fkey":
        raise InvalidPlantReference("Plant home object not found") from error
    raise error


async def read_plants() -> list[Plant]:
    async with await storage._connect() as connection:
        cursor = await connection.execute(
            f"SELECT {PLANT_COLUMNS} FROM plants ORDER BY created_date, id;"
        )
        return [map_row_to_plant(row) for row in await cursor.fetchall()]


async def read_plant(id: UUID) -> Plant | None:
    async with await storage._connect() as connection:
        cursor = await connection.execute(f"SELECT {PLANT_COLUMNS} FROM plants WHERE id = %s;", (id,))
        row = await cursor.fetchone()
        return map_row_to_plant(row) if row is not None else None


async def create_plant(data: PlantCreationDto) -> Plant:
    try:
        async with await storage._connect() as connection:
            cursor = await connection.execute(
                f"""
                INSERT INTO plants (id, home_object_id, planted_date, expected_harvest_date, notes)
                VALUES (%s, %s, %s, %s, %s) RETURNING {PLANT_COLUMNS};
                """,
                (uuid4(), data.home_object_id,
                 data.planted_date, data.expected_harvest_date, data.notes),
            )
            row = await cursor.fetchone()
            if row is None:
                raise RuntimeError("Plant insert did not return a row")
            return map_row_to_plant(row)
    except psycopg.errors.ForeignKeyViolation as error:
        raise_reference_error(error)


async def update_plant(id: UUID, data: PlantUpdateDto, *, updated_fields: set[str]) -> Plant | None:
    changes = {key: value for key, value in asdict(data).items() if key in updated_fields}
    if not changes:
        return await read_plant(id)
    try:
        async with await storage._connect() as connection:
            cursor = await connection.execute(
                sql.SQL("UPDATE plants SET {} WHERE id = %s RETURNING {};").format(
                    sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(key)) for key in changes),
                    sql.SQL(PLANT_COLUMNS),
                ),
                (*changes.values(), id),
            )
            row = await cursor.fetchone()
            return map_row_to_plant(row) if row is not None else None
    except psycopg.errors.ForeignKeyViolation as error:
        raise_reference_error(error)


async def delete_plant(id: UUID) -> bool:
    async with await storage._connect() as connection:
        await connection.execute("LOCK TABLE home_objects IN SHARE ROW EXCLUSIVE MODE;")
        await connection.execute("LOCK TABLE plants IN SHARE ROW EXCLUSIVE MODE;")
        cursor = await connection.execute("SELECT id, sections FROM plant_towers;")
        for row in await cursor.fetchall():
            sections = storage.map_tower_sections(row["sections"])
            if id not in plant_ids(sections):
                continue
            for section in sections:
                for slot in section.plant_slots:
                    slot.plants = [plant for plant in slot.plants if plant != id]
            await connection.execute(
                "UPDATE plant_towers SET sections = %s WHERE id = %s;",
                (Jsonb(sections_to_json(sections)), row["id"]),
            )
        cursor = await connection.execute("DELETE FROM plants WHERE id = %s;", (id,))
        return cursor.rowcount > 0
