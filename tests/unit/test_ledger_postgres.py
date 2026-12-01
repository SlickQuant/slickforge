"""The Postgres store against a real database.

Skipped unless SLICKFORGE_DATABASE_URL points at one. CI supplies it on the Linux job,
where Postgres runs as a service container. Each test gets its own schema, so parallel
runs cannot collide.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg.pq import TransactionStatus

from slickforge.core.keys import SigningKey
from slickforge.core.ledger import LedgerWriter, PostgresLedgerStore, schema, verify_records

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("SLICKFORGE_DATABASE_URL"), reason="needs SLICKFORGE_DATABASE_URL"),
]

NOW = datetime(2026, 12, 1, 21, 15, tzinfo=UTC)
TABLE = "decision_records"


@dataclass(slots=True)
class Harness:
    store: PostgresLedgerStore
    admin: psycopg.AsyncConnection[Any]
    schema_name: str

    @property
    def target(self) -> str:
        return f'"{self.schema_name}"."{TABLE}"'

    async def execute(self, sql: str) -> None:
        await self.admin.execute(sql)


@pytest.fixture
async def harness() -> AsyncIterator[Harness]:
    dsn = os.environ["SLICKFORGE_DATABASE_URL"]
    name = f"test_ledger_{uuid4().hex[:12]}"
    admin = await psycopg.AsyncConnection.connect(dsn, autocommit=True)
    await admin.execute(f'CREATE SCHEMA "{name}"')
    for statement in schema.statements(name):
        await admin.execute(statement)
    store = await PostgresLedgerStore.connect(dsn, schema_name=name)
    try:
        yield Harness(store=store, admin=admin, schema_name=name)
    finally:
        await store.close()
        for statement in schema.drop_statements(name):
            await admin.execute(statement)
        await admin.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
        await admin.close()


async def _write(harness: Harness, count: int, *, key: SigningKey | None = None) -> SigningKey:
    signing = key if key is not None else SigningKey.generate("ledger-test")
    writer = LedgerWriter(harness.store, key=signing)
    await writer.start()
    for index in range(count):
        written_at = NOW + timedelta(seconds=index)
        await writer.append("lesson", {"text": f"lesson {index}"}, as_of=NOW, written_at=written_at)
    await writer.aclose()
    return signing


async def test_the_schema_can_be_applied_twice(harness: Harness) -> None:
    for statement in schema.statements(harness.schema_name):
        await harness.execute(statement)


async def test_a_written_chain_reads_back_and_verifies(harness: Harness) -> None:
    key = await _write(harness, 3)

    records = await harness.store.read()
    report = verify_records(records, trusted={key.key_id: key.public_key()})

    assert [record.seq for record in records] == [1, 2, 3]
    assert records[1].prev_hash == records[0].body_hash
    assert records[0].prev_hash is None
    assert report.ok, report.problems


async def test_the_writer_resumes_from_the_stored_tail(harness: Harness) -> None:
    key = await _write(harness, 1)

    writer = LedgerWriter(harness.store, key=key)
    await writer.start()
    assert writer.head_seq == 1
    await writer.append("lesson", {"text": "second"}, as_of=NOW, written_at=NOW)
    await writer.aclose()

    assert [record.seq for record in await harness.store.read()] == [1, 2]


async def test_the_day_window_selects_on_written_at(harness: Harness) -> None:
    key = SigningKey.generate("ledger-test")
    writer = LedgerWriter(harness.store, key=key)
    await writer.start()
    await writer.append("lesson", {"text": "yesterday"}, as_of=NOW, written_at=NOW - timedelta(days=1))
    await writer.append("lesson", {"text": "today"}, as_of=NOW, written_at=NOW)
    await writer.aclose()

    start = datetime(NOW.year, NOW.month, NOW.day, tzinfo=UTC)
    today = await harness.store.read_written_between(start, start + timedelta(days=1))

    assert [record.seq for record in today] == [2]


async def test_update_delete_and_truncate_are_refused_by_the_triggers(harness: Harness) -> None:
    await _write(harness, 1)

    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        await harness.execute(f"UPDATE {harness.target} SET kind = 'review' WHERE seq = 1")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        await harness.execute(f"DELETE FROM {harness.target} WHERE seq = 1")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        await harness.execute(f"TRUNCATE {harness.target}")


async def test_a_duplicate_seq_is_refused_and_appends_go_on(harness: Harness) -> None:
    key = await _write(harness, 1)
    record = (await harness.store.read(1, 1))[0]

    with pytest.raises(psycopg.errors.UniqueViolation):
        await harness.store.append(record)

    assert await harness.store.tail() is not None, "the failed insert must not poison the connection"
    await _write(harness, 1, key=key)
    assert [item.seq for item in await harness.store.read()] == [1, 2]


async def test_a_read_leaves_no_transaction_open(harness: Harness) -> None:
    await harness.store.read()

    assert harness.store._conn.info.transaction_status is TransactionStatus.IDLE


async def test_the_store_needs_an_autocommit_connection(harness: Harness) -> None:
    conn = await psycopg.AsyncConnection.connect(os.environ["SLICKFORGE_DATABASE_URL"])
    try:
        with pytest.raises(ValueError, match="autocommit"):
            PostgresLedgerStore(conn)
    finally:
        await conn.close()


async def test_a_number_jsonb_rewrites_does_not_look_drifted(harness: Harness) -> None:
    key = SigningKey.generate("ledger-test")
    writer = LedgerWriter(harness.store, key=key)
    await writer.start()
    payload = {"values": [1e23, 1e20, 2.0, 5e-324, 1.5], "flag": True}
    await writer.append("lesson", payload, as_of=NOW, written_at=NOW)
    await writer.aclose()

    report = verify_records(await harness.store.read(), trusted={key.key_id: key.public_key()})

    assert report.ok, report.problems


async def test_the_json_columns_come_back_as_objects(harness: Harness) -> None:
    await _write(harness, 1)

    record = (await harness.store.read())[0]

    assert record.columns["payload"] == {"text": "lesson 0"}
    assert record.columns["kind"] == "lesson"
    assert record.columns["signer_key_id"] == "ledger-test"
