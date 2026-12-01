"""Verification: hashes, links, signatures, drifted columns and key rotation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from slickforge.core.keys import SigningKey
from slickforge.core.ledger import MemoryLedgerStore, StoredRecord, verify_range, verify_records
from tests.unit.ledger_helpers import NOW, start_writer


async def _store_of(records: Sequence[StoredRecord]) -> MemoryLedgerStore:
    store = MemoryLedgerStore()
    for record in records:
        await store.append(record)
    return store


async def test_a_clean_chain_verifies() -> None:
    writer, store, key = await start_writer(records=3)

    report = verify_records(await store.read(), trusted={key.key_id: key.public_key()})

    assert report.ok, report.problems
    assert report.checked == 3
    assert (report.first_seq, report.last_seq) == (1, 3)
    await writer.aclose()


async def test_a_changed_byte_fails_the_hash_without_a_cascade() -> None:
    writer, store, key = await start_writer(records=3)
    records = await store.read()
    records[1] = replace(records[1], body=records[1].body.replace(b"lesson 1", b"lesson 9"))

    report = verify_records(records, trusted={key.key_id: key.public_key()})
    kinds = [problem.kind for problem in report.problems]

    assert kinds[0] == "hash"
    assert "signature" not in kinds, "a record whose bytes changed cannot be checked for a signature"
    await writer.aclose()


async def test_reordering_is_caught() -> None:
    writer, store, key = await start_writer(records=3)
    records = await store.read()
    records[1], records[2] = records[2], records[1]

    kinds = {
        problem.kind for problem in verify_records(records, trusted={key.key_id: key.public_key()}).problems
    }

    assert {"sequence", "link"} <= kinds
    await writer.aclose()


async def test_a_column_that_disagrees_with_its_body_is_reported() -> None:
    writer, store, key = await start_writer(records=2)
    records = await store.read()
    records[1] = replace(records[1], columns={**records[1].columns, "kind": "review"})

    report = verify_records(records, trusted={key.key_id: key.public_key()})

    assert any(problem.kind == "column" and "kind" in problem.detail for problem in report.problems)
    await writer.aclose()


async def test_a_meta_column_that_disagrees_is_reported() -> None:
    writer, store, key = await start_writer(records=1)
    records = await store.read()
    records[0] = replace(records[0], columns={**records[0].columns, "model_ids": ["ghost-model"]})

    report = verify_records(records, trusted={key.key_id: key.public_key()})

    assert any(problem.kind == "column" and "model_ids" in problem.detail for problem in report.problems)
    await writer.aclose()


async def test_an_unknown_signing_key_is_reported() -> None:
    writer, store, _ = await start_writer(records=1)

    report = verify_records(await store.read(), trusted={})

    assert [problem.kind for problem in report.problems] == ["unknown-key"]
    await writer.aclose()


async def test_a_signature_over_other_bytes_is_reported() -> None:
    writer, store, key = await start_writer(records=2)
    records = await store.read()
    records[1] = replace(records[1], signature=key.sign(b"some other decision"))

    kinds = {
        problem.kind for problem in verify_records(records, trusted={key.key_id: key.public_key()}).problems
    }

    assert "signature" in kinds
    await writer.aclose()


async def test_a_rotated_key_verifies_while_both_keys_are_trusted() -> None:
    writer, store, old = await start_writer(key_id="ledger-2026-11", records=2)
    records = await store.read()
    replacement = SigningKey.generate("ledger-2026-12")

    trusted = {old.key_id: old.public_key(), replacement.key_id: replacement.public_key()}
    assert verify_records(records, trusted=trusted).ok

    retired = {replacement.key_id: replacement.public_key()}
    assert not verify_records(records, trusted=retired).ok
    await writer.aclose()


async def test_a_range_verifies_against_the_previous_hash() -> None:
    writer, store, key = await start_writer(records=3)
    records = await store.read()

    report = verify_records(
        records[1:], trusted={key.key_id: key.public_key()}, expect_prev=records[0].body_hash
    )

    assert report.ok, report.problems
    assert report.checked == 2
    await writer.aclose()


def test_an_empty_run_is_not_an_error() -> None:
    report = verify_records([], trusted={})

    assert report.ok
    assert report.checked == 0
    assert report.first_seq is None


async def test_a_payload_with_a_list_does_not_look_drifted() -> None:
    writer, store, key = await start_writer()
    await writer.append("lesson", {"tags": ["a", {"b": [1]}]}, as_of=NOW, written_at=NOW)

    report = verify_records(await store.read(), trusted={key.key_id: key.public_key()})

    assert report.ok, report.problems
    await writer.aclose()


@pytest.mark.parametrize(
    ("signed", "column", "ok"),
    [
        (1, True, False),
        (True, 1, False),
        (1, 1.0, True),
        (1e23, 10**23, True),  # the integer jsonb hands back
        (1e23, 10**23 * 2, False),
        (1.5, 10**400, False),  # no double holds it
        ([1], [True], False),
        ({"a": 1}, {"a": 1, "b": 2}, False),
    ],
)
async def test_columns_compare_as_json_values(signed: object, column: object, ok: bool) -> None:
    writer, store, key = await start_writer()
    await writer.append("lesson", {"value": signed}, as_of=NOW, written_at=NOW)
    record = (await store.read())[0]
    altered = replace(record, columns={**record.columns, "payload": {"value": column}})

    assert verify_records([altered], trusted={key.key_id: key.public_key()}).ok is ok
    await writer.aclose()


@pytest.mark.parametrize("signature", ["", "!!!x", "é", "AAAA"])
async def test_a_malformed_signature_is_a_finding_not_a_crash(signature: str) -> None:
    writer, store, key = await start_writer(records=1)
    records = [replace((await store.read())[0], signature=signature)]

    report = verify_records(records, trusted={key.key_id: key.public_key()})

    assert [problem.kind for problem in report.problems] == ["signature"]
    await writer.aclose()


async def test_a_range_must_hold_the_records_it_names() -> None:
    writer, store, key = await start_writer(records=4)
    records = await store.read()
    trusted = {key.key_id: key.public_key()}
    await writer.aclose()

    assert (await verify_range(store, trusted=trusted)).ok
    assert (await verify_range(store, trusted=trusted, start=2, end=3)).ok
    assert (await verify_range(store, trusted=trusted, start=5)).ok, "nothing after the tail yet"
    assert not (await verify_range(store, trusted=trusted, start=2, end=9)).ok, "5..9 are missing"
    assert not (await verify_range(store, trusted=trusted, start=3, end=2)).ok
    assert not (await verify_range(store, trusted=trusted, start=6)).ok, "5 is missing"

    headless = await _store_of(records[1:])
    assert not (await verify_range(headless, trusted=trusted)).ok
    assert not (await verify_range(headless, trusted=trusted, start=2)).ok, "2 links to a missing record"


async def test_an_emptied_ledger_fails_a_range_that_was_written() -> None:
    assert (await verify_range(MemoryLedgerStore(), trusted={})).ok, "a fresh ledger is empty"
    assert not (await verify_range(MemoryLedgerStore(), trusted={}, end=3)).ok
