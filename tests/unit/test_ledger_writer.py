"""The writer: gapless sequence under concurrency, links, and a broken tail."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import replace
from itertools import pairwise

import pytest
from pydantic import ValidationError

from slickforge.core.keys import SigningKey
from slickforge.core.ledger import (
    LedgerBrokenChain,
    LedgerWriter,
    LedgerWriterClosed,
    MemoryLedgerStore,
    StoredRecord,
)
from slickforge.core.schemas import RecordMeta
from tests.unit.ledger_helpers import NOW, lesson, start_writer


def _ledger_tasks() -> list[asyncio.Task[object]]:
    return [task for task in asyncio.all_tasks() if task.get_name() == "ledger-writer"]


async def test_appends_are_sequential_and_linked() -> None:
    writer, store, _ = await start_writer(records=3)

    records = await store.read()

    assert [record.seq for record in records] == [1, 2, 3]
    assert records[0].prev_hash is None
    assert all(later.prev_hash == earlier.body_hash for earlier, later in pairwise(records))
    assert writer.head_seq == 3
    await writer.aclose()


async def test_ten_thousand_records_from_eight_producers_stay_gapless() -> None:
    writer, store, _ = await start_writer()
    per_producer = 1250

    async def produce(name: str) -> None:
        for index in range(per_producer):
            await writer.append("lesson", lesson(f"{name}-{index}"), as_of=NOW, written_at=NOW)

    await asyncio.gather(*(produce(f"producer-{number}") for number in range(8)))
    records = await store.read()

    assert [record.seq for record in records] == list(range(1, 8 * per_producer + 1))
    assert all(later.prev_hash == earlier.body_hash for earlier, later in pairwise(records))
    await writer.aclose()


async def test_the_writer_stamps_the_key_it_signs_with() -> None:
    writer, store, key = await start_writer(records=1)

    record = (await store.read())[0]

    assert json.loads(record.body)["meta"]["signer_key_id"] == key.key_id
    assert record.columns["signer_key_id"] == key.key_id
    await writer.aclose()


async def test_a_meta_that_names_another_key_is_refused() -> None:
    writer, _, _ = await start_writer()

    with pytest.raises(ValueError, match="signs with"):
        await writer.append(
            "lesson", lesson("x"), as_of=NOW, written_at=NOW, meta=RecordMeta(signer_key_id="someone-else")
        )

    assert writer.head_seq == 0
    await writer.aclose()


async def test_append_before_start_is_refused() -> None:
    writer = LedgerWriter(MemoryLedgerStore(), key=SigningKey.generate("ledger-a"))

    with pytest.raises(RuntimeError, match="start"):
        await writer.append("lesson", lesson("x"), as_of=NOW, written_at=NOW)


async def test_a_closed_writer_refuses_more_records() -> None:
    writer, _, _ = await start_writer(records=1)
    await writer.aclose()

    with pytest.raises(LedgerWriterClosed):
        await writer.append("lesson", lesson("late"), as_of=NOW, written_at=NOW)


async def test_an_invalid_payload_reaches_the_caller_and_leaves_the_head_alone() -> None:
    writer, _, _ = await start_writer()

    with pytest.raises(ValidationError):
        await writer.append("signal", {"id": "only-an-id"}, as_of=NOW, written_at=NOW)

    assert writer.head_seq == 0
    await writer.aclose()


async def test_start_refuses_a_tail_whose_bytes_were_changed() -> None:
    _, store, _ = await start_writer(records=2)
    records = await store.read()
    tampered = MemoryLedgerStore()
    await tampered.append(records[0])
    await tampered.append(replace(records[1], body=records[1].body + b" "))

    with pytest.raises(LedgerBrokenChain, match="hash"):
        await LedgerWriter(tampered, key=SigningKey.generate("ledger-a")).start()


async def test_start_refuses_a_record_that_does_not_link() -> None:
    _, store, _ = await start_writer(records=2)
    records = await store.read()
    broken = MemoryLedgerStore()
    await broken.append(records[0])
    await broken.append(replace(records[1], prev_hash="f" * 64))

    with pytest.raises(LedgerBrokenChain, match="link"):
        await LedgerWriter(broken, key=SigningKey.generate("ledger-a")).start()


class _FragileStore(MemoryLedgerStore):
    fail_next = False

    async def append(self, record: StoredRecord) -> None:
        if self.fail_next:
            self.fail_next = False
            raise OSError("disk full")
        await super().append(record)


async def test_a_failed_append_does_not_advance_the_head() -> None:
    store = _FragileStore()
    writer = LedgerWriter(store, key=SigningKey.generate("ledger-a"))
    await writer.start()
    await writer.append("lesson", lesson("first"), as_of=NOW, written_at=NOW)

    store.fail_next = True
    with pytest.raises(OSError, match="disk full"):
        await writer.append("lesson", lesson("second"), as_of=NOW, written_at=NOW)

    assert writer.head_seq == 1
    await writer.append("lesson", lesson("second"), as_of=NOW, written_at=NOW)
    assert writer.head_seq == 2
    await writer.aclose()


class _GatedStore(MemoryLedgerStore):
    """Holds every append until the test opens the gate."""

    def __init__(self) -> None:
        super().__init__()
        self.entered = asyncio.Event()
        self.gate = asyncio.Event()

    async def append(self, record: StoredRecord) -> None:
        self.entered.set()
        await self.gate.wait()
        await super().append(record)


async def test_a_caller_that_gives_up_does_not_kill_the_writer() -> None:
    store = _GatedStore()
    writer, _, _ = await start_writer(store=store)
    storing = asyncio.create_task(writer.append("lesson", lesson("first"), as_of=NOW, written_at=NOW))
    await store.entered.wait()
    queued = asyncio.create_task(writer.append("lesson", lesson("second"), as_of=NOW, written_at=NOW))
    await asyncio.sleep(0)

    storing.cancel()
    queued.cancel()
    await asyncio.gather(storing, queued, return_exceptions=True)
    store.gate.set()
    third = writer.append("lesson", lesson("third"), as_of=NOW, written_at=NOW)
    record = await asyncio.wait_for(third, timeout=5)

    assert record.seq == 2, "the first was already being stored, the second never started"
    assert [item.columns["payload"]["text"] for item in await store.read()] == ["first", "third"]
    await writer.aclose()


async def test_a_cancelled_writer_frees_its_callers() -> None:
    store = _GatedStore()
    writer, _, _ = await start_writer(store=store)
    callers = [
        asyncio.create_task(writer.append("lesson", lesson(f"{index}"), as_of=NOW, written_at=NOW))
        for index in range(3)
    ]
    await store.entered.wait()

    _ledger_tasks()[0].cancel()
    results = await asyncio.wait_for(asyncio.gather(*callers, return_exceptions=True), timeout=5)

    assert all(isinstance(result, LedgerWriterClosed) for result in results)
    with pytest.raises(LedgerWriterClosed):
        await writer.append("lesson", lesson("late"), as_of=NOW, written_at=NOW)
    await writer.aclose()


async def test_cancelling_aclose_still_stores_what_was_queued() -> None:
    store = _GatedStore()
    writer, _, _ = await start_writer(store=store)
    append = asyncio.create_task(writer.append("lesson", lesson("first"), as_of=NOW, written_at=NOW))
    await store.entered.wait()
    closing = asyncio.create_task(writer.aclose())
    await asyncio.sleep(0)

    closing.cancel()
    await asyncio.gather(closing, return_exceptions=True)
    store.gate.set()

    assert (await asyncio.wait_for(append, timeout=5)).seq == 1
    await writer.aclose()


class _SlowTailStore(MemoryLedgerStore):
    async def tail(self) -> StoredRecord | None:
        await asyncio.sleep(0)
        return await super().tail()


async def test_concurrent_starts_make_one_writer() -> None:
    writer = LedgerWriter(_SlowTailStore(), key=SigningKey.generate("ledger-a"))

    await asyncio.gather(writer.start(), writer.start())

    assert len(_ledger_tasks()) == 1
    await writer.aclose()


async def test_start_refuses_a_tail_whose_predecessor_is_gone() -> None:
    _, store, _ = await start_writer(records=3)
    records = await store.read()
    gapped = MemoryLedgerStore()
    await gapped.append(records[0])
    await gapped.append(records[2])

    with pytest.raises(LedgerBrokenChain, match="record 2 is missing"):
        await LedgerWriter(gapped, key=SigningKey.generate("ledger-a")).start()


async def test_start_refuses_a_first_record_that_links_somewhere() -> None:
    _, store, _ = await start_writer(records=1)
    linked = MemoryLedgerStore()
    await linked.append(replace((await store.read())[0], prev_hash="f" * 64))

    with pytest.raises(LedgerBrokenChain, match="link"):
        await LedgerWriter(linked, key=SigningKey.generate("ledger-a")).start()


async def test_start_refuses_a_tail_this_key_did_not_sign() -> None:
    _, store, key = await start_writer(records=2)
    records = await store.read()
    body = records[1].body.replace(b"lesson 1", b"lesson 9")
    forged = replace(records[1], body=body, body_hash=hashlib.sha256(body).hexdigest())
    tampered = MemoryLedgerStore()
    await tampered.append(records[0])
    await tampered.append(forged)

    with pytest.raises(LedgerBrokenChain, match="signature"):
        await LedgerWriter(tampered, key=key).start()


async def test_start_accepts_a_tail_signed_by_the_key_before_rotation() -> None:
    _, store, _ = await start_writer(key_id="ledger-2026-11", records=2)
    writer = LedgerWriter(store, key=SigningKey.generate("ledger-2026-12"))

    await writer.start()

    assert writer.head_seq == 2
    await writer.aclose()


@pytest.mark.parametrize("change", ["deleted", "rewritten", "extended"])
async def test_append_refuses_a_tail_that_changed_underneath(change: str) -> None:
    writer, store, key = await start_writer(records=2)
    tail = (await store.read())[1]
    if change == "deleted":
        del store._records[2]
    elif change == "rewritten":
        store._records[2] = replace(tail, body=tail.body + b" ")
    else:
        other = LedgerWriter(store, key=key)
        await other.start()
        await other.append("lesson", lesson("another process"), as_of=NOW, written_at=NOW)
        await other.aclose()
    count = len(await store.read())

    with pytest.raises(LedgerBrokenChain, match="stored chain"):
        await writer.append("lesson", lesson("third"), as_of=NOW, written_at=NOW)

    assert len(await store.read()) == count
    await writer.aclose()


class _LostAckStore(MemoryLedgerStore):
    lose_next = False

    async def append(self, record: StoredRecord) -> None:
        await super().append(record)
        if self.lose_next:
            self.lose_next = False
            raise OSError("connection reset after commit")


async def test_a_lost_ack_does_not_wedge_the_writer() -> None:
    store = _LostAckStore()
    writer, _, _ = await start_writer(store=store, records=1)

    store.lose_next = True
    with pytest.raises(OSError, match="reset"):
        await writer.append("lesson", lesson("stored anyway"), as_of=NOW, written_at=NOW)
    record = await writer.append("lesson", lesson("next"), as_of=NOW, written_at=NOW)

    records = await store.read()
    assert record.seq == 3
    assert all(later.prev_hash == earlier.body_hash for earlier, later in pairwise(records))
    await writer.aclose()
