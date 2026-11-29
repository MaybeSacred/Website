from dataclasses import asdict
from typing import Any, Literal
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from . import postgres_data as storage
from .domain.home_object_definition import (
    DefinitionInUse, HomeObjectDefinition, HomeObjectDefinitionCreationDto,
    HomeObjectDefinitionUpdateDto, parse_symbol,
)

DEFINITION_COLUMNS = "id, name, descriptive_image, urls, description, symbol, created_date, last_updated_date"

def map_row_to_definition(row: dict[str, Any]) -> HomeObjectDefinition:
    return HomeObjectDefinition(
        id=row["id"], name=row["name"], descriptive_image=row["descriptive_image"],
        urls=row["urls"], description=row["description"], symbol=parse_symbol(row["symbol"]),
        metadata=storage.map_row_to_metadata(row),
    )


async def read_definitions() -> list[HomeObjectDefinition]:
    async with await storage._connect() as connection:
        cursor = await connection.execute(
            f"SELECT {DEFINITION_COLUMNS} FROM home_object_definitions ORDER BY created_date, id;"
        )
        return [map_row_to_definition(row) for row in await cursor.fetchall()]


async def read_definition(id: UUID) -> HomeObjectDefinition | None:
    async with await storage._connect() as connection:
        cursor = await connection.execute(f"SELECT {DEFINITION_COLUMNS} FROM home_object_definitions WHERE id = %s;", (id,))
        row = await cursor.fetchone()
        return map_row_to_definition(row) if row is not None else None


async def create_definition(data: HomeObjectDefinitionCreationDto) -> HomeObjectDefinition:
    async with await storage._connect() as connection:
        cursor = await connection.execute(
            """
            INSERT INTO home_object_definitions (id, name, descriptive_image, urls, description, symbol)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING *;
            """,
            (uuid4(), data.name, data.descriptive_image, Jsonb(data.urls), data.description,
             Jsonb(asdict(data.symbol)) if data.symbol is not None else None),
        )
        row = await cursor.fetchone()
        if row is None:
            raise RuntimeError("Home object definition insert did not return a row")
        return map_row_to_definition(row)


async def update_definition(
    id: UUID, data: HomeObjectDefinitionUpdateDto, *, updated_fields: set[str],
) -> HomeObjectDefinition | None:
    changes = {key: value for key, value in asdict(data).items() if key in updated_fields}
    if not changes:
        return await read_definition(id)
    async with await storage._connect() as connection:
        assignments: list[sql.Composable] = [
            sql.SQL("{} = %s").format(sql.Identifier(key)) for key in changes
        ]
        if "symbol" in changes:
            assignments.extend([sql.SQL("symbol_image = NULL"), sql.SQL("symbol_image_media_type = NULL")])
        if "descriptive_image" in changes:
            assignments.extend([sql.SQL("descriptive_image_data = NULL"), sql.SQL("descriptive_image_media_type = NULL")])
        cursor = await connection.execute(
            sql.SQL("UPDATE home_object_definitions SET {} WHERE id = %s RETURNING {};").format(
                sql.SQL(", ").join(assignments), sql.SQL(DEFINITION_COLUMNS),
            ),
            (*[Jsonb(value) if key in ("urls", "symbol") and value is not None else value
               for key, value in changes.items()], id),
        )
        row = await cursor.fetchone()
        return map_row_to_definition(row) if row is not None else None


async def delete_definition(id: UUID) -> bool:
    try:
        async with await storage._connect() as connection:
            cursor = await connection.execute("DELETE FROM home_object_definitions WHERE id = %s;", (id,))
            return cursor.rowcount > 0
    except psycopg.errors.ForeignKeyViolation as error:
        if error.diag.constraint_name != "home_objects_definition_id_fkey":
            raise
        raise DefinitionInUse("Clear home object definition references before deleting this definition") from error


async def write_symbol_image(
    id: UUID, data: bytes, media_type: str, image_url: str,
) -> HomeObjectDefinition | None:
    return await write_definition_image(id, data, media_type, image_url, "symbol")


async def write_definition_image(
    id: UUID, data: bytes, media_type: str, image_url: str, kind: Literal["symbol", "descriptive"],
) -> HomeObjectDefinition | None:
    columns = ("symbol_image", "symbol_image_media_type", "symbol") if kind == "symbol" else (
        "descriptive_image_data", "descriptive_image_media_type", "descriptive_image",
    )
    async with await storage._connect() as connection:
        cursor = await connection.execute(
            sql.SQL("UPDATE home_object_definitions SET {} = %s, {} = %s, {} = %s WHERE id = %s RETURNING {};")
            .format(*(sql.Identifier(column) for column in columns), sql.SQL(DEFINITION_COLUMNS)),
            (data, media_type, Jsonb({"type": "image", "image": image_url}) if kind == "symbol" else image_url, id),
        )
        row = await cursor.fetchone()
        return map_row_to_definition(row) if row is not None else None


async def read_symbol_image(id: UUID) -> tuple[bytes, str] | None:
    return await read_definition_image(id, "symbol")


async def read_definition_image(id: UUID, kind: Literal["symbol", "descriptive"]) -> tuple[bytes, str] | None:
    data_column, type_column = ("symbol_image", "symbol_image_media_type") if kind == "symbol" else (
        "descriptive_image_data", "descriptive_image_media_type",
    )
    async with await storage._connect() as connection:
        cursor = await connection.execute(
            sql.SQL("SELECT {} AS image_data, {} AS media_type FROM home_object_definitions "
                    "WHERE id = %s AND {} IS NOT NULL;").format(
                sql.Identifier(data_column), sql.Identifier(type_column), sql.Identifier(data_column),
            ), (id,),
        )
        row = await cursor.fetchone()
        return (bytes(row["image_data"]), row["media_type"]) if row is not None else None
