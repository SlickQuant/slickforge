"""The Postgres store for the public chain (WP0.3).

Same shape as the internal store, with one difference the trigger enforces: a row can gain
its timestamp and nothing else. The body and its salt go in one transaction, so any record
the hub serves is one the core can still open.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal, cast

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from slickforge.core.ledger import schema
from slickforge.core.ledger.merkle import ProofStep
from slickforge.core.ledger.public import PublicRow, PublicStore
from slickforge.core.ledger.timestamp import TimestampToken, token_from_json, token_to_json

_SELECT = (
    "public_seq, body, body_hash, public_prev_hash, internal_commitment, signer_key_id, "
    "signature, product, published_at, batch_proof, timestamp_token"
)
_INSERT = f"INSERT INTO {{records}} ({_SELECT}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"


class PostgresPublicStore(PublicStore):
    def __init__(self, conn: psycopg.AsyncConnection[Any], *, schema_name: str = "public") -> None:
        if not conn.autocommit:
            raise ValueError("the public store needs an autocommit connection")
        self._conn = conn
        self._records = schema.qualified(schema_name, "public_records")
        self._salts = schema.qualified(schema_name, "public_salts")

    @classmethod
    async def connect(cls, dsn: str, *, schema_name: str = "public") -> PostgresPublicStore:
        conn = await psycopg.AsyncConnection.connect(dsn, autocommit=True)
        await conn.execute("SET synchronous_commit = on")
        return cls(conn, schema_name=schema_name)

    async def tail(self) -> PublicRow | None:
        rows = await self._fetch(
            f"SELECT {_SELECT} FROM {self._records} ORDER BY public_seq DESC LIMIT 1", []
        )
        return rows[0] if rows else None

    async def append(self, row: PublicRow, salt: bytes) -> None:
        async with self._conn.transaction():
            await self._conn.execute(
                _INSERT.format(records=self._records),
                (
                    row.public_seq,
                    row.body,
                    row.body_hash,
                    row.public_prev_hash,
                    row.internal_commitment,
                    row.signer_key_id,
                    row.signature,
                    row.product,
                    row.published_at,
                    Jsonb([{"sibling": step.sibling, "side": step.side} for step in row.batch_proof]),
                    None if row.stamp is None else Jsonb(token_to_json(row.stamp)),
                ),
            )
            await self._conn.execute(
                f"INSERT INTO {self._salts} (public_seq, salt) VALUES (%s, %s)",
                (row.public_seq, salt),
            )

    async def read(self, start: int | None = None, end: int | None = None) -> list[PublicRow]:
        clauses: list[str] = []
        params: list[Any] = []
        if start is not None:
            clauses.append("public_seq >= %s")
            params.append(start)
        if end is not None:
            clauses.append("public_seq <= %s")
            params.append(end)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return await self._fetch(f"SELECT {_SELECT} FROM {self._records}{where} ORDER BY public_seq", params)

    async def salt(self, public_seq: int) -> bytes | None:
        async with self._conn.cursor(row_factory=dict_row) as cursor:
            await cursor.execute(f"SELECT salt FROM {self._salts} WHERE public_seq = %s", (public_seq,))
            row = await cursor.fetchone()
        return None if row is None else bytes(row["salt"])

    async def attach_stamp(self, public_seq: int, proof: Sequence[ProofStep], token: TimestampToken) -> None:
        steps = Jsonb([{"sibling": step.sibling, "side": step.side} for step in proof])
        cursor = await self._conn.execute(
            f"UPDATE {self._records} SET batch_proof = %s, timestamp_token = %s, stamped_at = %s "
            "WHERE public_seq = %s",
            (steps, Jsonb(token_to_json(token)), token.gen_time, public_seq),
        )
        if cursor.rowcount != 1:
            raise KeyError(public_seq)

    async def close(self) -> None:
        await self._conn.close()

    async def _fetch(self, sql: str, params: list[Any]) -> list[PublicRow]:
        async with self._conn.cursor(row_factory=dict_row) as cursor:
            await cursor.execute(sql, params)
            return [_row(row) for row in await cursor.fetchall()]


def _row(row: Mapping[str, Any]) -> PublicRow:
    proof = tuple(_step(step) for step in row["batch_proof"] or [])
    token = None if row["timestamp_token"] is None else token_from_json(row["timestamp_token"])
    return PublicRow(
        public_seq=row["public_seq"],
        body=bytes(row["body"]),
        body_hash=row["body_hash"],
        public_prev_hash=row["public_prev_hash"],
        internal_commitment=row["internal_commitment"],
        signer_key_id=row["signer_key_id"],
        signature=row["signature"],
        product=row["product"],
        published_at=row["published_at"],
        batch_proof=proof,
        stamp=token,
    )


def _step(step: Mapping[str, Any]) -> ProofStep:
    side = step.get("side")
    if side not in ("left", "right"):
        raise ValueError(f"{side!r} is not a proof side")
    return ProofStep(str(step["sibling"]), cast("Literal['left', 'right']", side))
