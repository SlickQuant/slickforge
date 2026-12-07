"""The Postgres public store: rows, salts, and what the trigger allows."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import psycopg
import pytest

from slickforge.core.keys import SigningKey
from slickforge.core.ledger import (
    PostgresPublicStore,
    PublicWriter,
    imprint_for,
    schema,
    stamp_batch,
    verify_public_chain,
    verify_row_stamp,
)
from slickforge.core.ledger.timestamp import TimestampToken
from slickforge.core.schemas import PublicSignal

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("SLICKFORGE_DATABASE_URL"), reason="needs SLICKFORGE_DATABASE_URL"),
]

NOW = datetime(2026, 12, 1, 21, 15, tzinfo=UTC)


def _signal(index: int) -> PublicSignal:
    return PublicSignal(
        record_id=f"sig_{index}",
        product="crypto_daily@3",
        published_at=NOW,
        instrument="CRP:COINBASE:BTC-USD",
        direction="long",
        score=0.4,
        horizon_sessions=10,
        entry="next_close",
        benchmark=None,
        predicted_event="excess_return_positive",
        scoring_contract="settle-v1",
        confidence=0.5,
        invalidation="a daily close 6% below the entry close",
        risk_label="high",
        summary="Funding has reset.",
        disclaimer_id="retail-v2",
    )


class FakeAuthority:
    async def stamp(self, root_hex: str) -> TimestampToken:
        return TimestampToken(
            tsa="https://tsa.example", imprint=imprint_for(root_hex), gen_time=NOW, token=b"0\x03stub"
        )


@dataclass(slots=True)
class Harness:
    store: PostgresPublicStore
    admin: psycopg.AsyncConnection[Any]
    schema_name: str

    @property
    def records(self) -> str:
        return f'"{self.schema_name}"."public_records"'

    async def execute(self, sql: str) -> None:
        await self.admin.execute(sql)


@pytest.fixture
async def harness() -> AsyncIterator[Harness]:
    dsn = os.environ["SLICKFORGE_DATABASE_URL"]
    name = f"test_public_{uuid4().hex[:12]}"
    admin = await psycopg.AsyncConnection.connect(dsn, autocommit=True)
    await admin.execute(f'CREATE SCHEMA "{name}"')
    for statement in schema.public_statements(name):
        await admin.execute(statement)
    store = await PostgresPublicStore.connect(dsn, schema_name=name)
    try:
        yield Harness(store=store, admin=admin, schema_name=name)
    finally:
        await store.close()
        for statement in schema.public_drop_statements(name):
            await admin.execute(statement)
        await admin.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
        await admin.close()


async def _write(harness: Harness, count: int) -> SigningKey:
    key = SigningKey.generate("pub-test")
    writer = PublicWriter(harness.store, key=key)
    await writer.start()
    for index in range(count):
        await writer.append(_signal(index), internal_body_hash=f"{index + 1:064x}")
    await writer.aclose()
    return key


async def test_records_and_salts_round_trip(harness: Harness) -> None:
    key = await _write(harness, 2)

    rows = await harness.store.read()
    salt = await harness.store.salt(1)

    assert [row.public_seq for row in rows] == [1, 2]
    assert rows[1].public_prev_hash == rows[0].body_hash
    assert salt is not None
    assert len(salt) == 32
    assert verify_public_chain(rows, trusted={key.key_id: key.public_key()}).ok


async def test_the_writer_resumes_from_the_tail(harness: Harness) -> None:
    key = await _write(harness, 1)

    writer = PublicWriter(harness.store, key=key)
    await writer.start()
    assert writer.head_seq == 1
    await writer.append(_signal(1), internal_body_hash="b" * 64)
    await writer.aclose()

    assert [row.public_seq for row in await harness.store.read()] == [1, 2]


async def test_attaching_a_stamp_is_allowed(harness: Harness) -> None:
    await _write(harness, 2)
    rows = await harness.store.read()

    batch = await stamp_batch(rows, FakeAuthority())
    for row in rows:
        await harness.store.attach_stamp(row.public_seq, batch.proofs[row.public_seq], batch.token)

    stamped = await harness.store.read()
    assert all(verify_row_stamp(row, root=batch.root) is None for row in stamped)
    assert stamped[0].stamp is not None


async def test_changing_the_body_is_refused(harness: Harness) -> None:
    await _write(harness, 1)

    with pytest.raises(psycopg.errors.RaiseException, match="only the timestamp"):
        await harness.execute(f"UPDATE {harness.records} SET body = body || ' ' WHERE public_seq = 1")


async def test_deleting_a_row_is_refused(harness: Harness) -> None:
    await _write(harness, 1)

    with pytest.raises(psycopg.errors.RaiseException, match="cannot lose rows"):
        await harness.execute(f"DELETE FROM {harness.records} WHERE public_seq = 1")
