"""The Postgres store for sealed records (WP0.3).

Every append commits on its own with ``synchronous_commit`` on, so a record is durable
before its Ack comes back. The connection runs in autocommit: a refused INSERT leaves no
aborted transaction to fail the next append, and a read leaves nothing idle. One fsync per
record holds this to a few hundred per second, short of the 2k the plan targets. That is
enough at one decision a day. Group commit is the next step if the ledger ever gets hot.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from slickforge.core.ledger import schema
from slickforge.core.ledger.store import COLUMN_NAMES, StoredRecord

_SELECT = "seq, body, body_hash, prev_hash, signature, " + ", ".join(COLUMN_NAMES)
_INSERT = (
    "INSERT INTO {target} (seq, body, body_hash, prev_hash, signature, "
    + ", ".join(COLUMN_NAMES)
    + ") VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)


class PostgresLedgerStore:
    def __init__(
        self,
        conn: psycopg.AsyncConnection[Any],
        *,
        schema_name: str = "public",
        table: str = "decision_records",
    ) -> None:
        if not conn.autocommit:
            raise ValueError("the ledger store needs an autocommit connection")
        self._conn = conn
        self._target = schema.qualified(schema_name, table)

    @classmethod
    async def connect(
        cls, dsn: str, *, schema_name: str = "public", table: str = "decision_records"
    ) -> PostgresLedgerStore:
        conn = await psycopg.AsyncConnection.connect(dsn, autocommit=True)
        await conn.execute("SET synchronous_commit = on")
        return cls(conn, schema_name=schema_name, table=table)

    async def tail(self) -> StoredRecord | None:
        rows = await self._fetch(f"SELECT {_SELECT} FROM {self._target} ORDER BY seq DESC LIMIT 1", [])
        return rows[0] if rows else None

    async def append(self, record: StoredRecord) -> None:
        columns = record.columns
        await self._conn.execute(
            _INSERT.format(target=self._target),
            (
                record.seq,
                record.body,
                record.body_hash,
                record.prev_hash,
                record.signature,
                columns["kind"],
                columns["as_of"],
                columns["written_at"],
                Jsonb(columns["payload"]),
                Jsonb(columns["meta"]),
                list(columns["model_ids"]),
                columns["prompt_hash"],
                columns["data_snapshot_id"],
                columns["signer_key_id"],
            ),
        )

    async def read(self, start: int | None = None, end: int | None = None) -> list[StoredRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if start is not None:
            clauses.append("seq >= %s")
            params.append(start)
        if end is not None:
            clauses.append("seq <= %s")
            params.append(end)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return await self._fetch(f"SELECT {_SELECT} FROM {self._target}{where} ORDER BY seq", params)

    async def read_written_between(self, start: datetime, end: datetime) -> list[StoredRecord]:
        sql = f"SELECT {_SELECT} FROM {self._target} WHERE written_at >= %s AND written_at < %s ORDER BY seq"
        return await self._fetch(sql, [start, end])

    async def close(self) -> None:
        await self._conn.close()

    async def _fetch(self, sql: str, params: list[Any]) -> list[StoredRecord]:
        async with self._conn.cursor(row_factory=dict_row) as cursor:
            await cursor.execute(sql, params)
            return [_record(row) for row in await cursor.fetchall()]


def _record(row: Mapping[str, Any]) -> StoredRecord:
    columns = {name: row[name] for name in COLUMN_NAMES}
    columns["model_ids"] = list(columns["model_ids"])
    return StoredRecord(
        seq=row["seq"],
        body=bytes(row["body"]),
        body_hash=row["body_hash"],
        prev_hash=row["prev_hash"],
        signature=row["signature"],
        columns=columns,
    )
