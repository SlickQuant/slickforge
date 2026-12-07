"""The public chain: commitments, links, publication signatures and timestamps."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from slickforge.core.canonical import canonical_json_bytes
from slickforge.core.keys import SigningKey
from slickforge.core.ledger import (
    MemoryPublicStore,
    PublicBrokenChain,
    PublicRow,
    PublicWriter,
    commitment,
    imprint_for,
    merkle_root,
    signing_preimage,
    stamp_batch,
    token_from_json,
    token_to_json,
    verify_public_chain,
    verify_row_stamp,
)
from slickforge.core.ledger.timestamp import TimestampToken
from slickforge.core.schemas import PublicRecord, PublicSignal

PUBLISHED = datetime(2026, 12, 1, 21, 15, tzinfo=UTC)
INTERNAL_HASH = "a" * 64
KEY = SigningKey.generate("pub-2026-11")


def public_signal(**over: Any) -> PublicSignal:
    base: dict[str, Any] = {
        "record_id": "sig_00",
        "product": "crypto_daily@3",
        "published_at": PUBLISHED,
        "instrument": "CRP:COINBASE:BTC-USD",
        "direction": "long",
        "score": 0.42,
        "horizon_sessions": 10,
        "entry": "next_close",
        "benchmark": None,
        "predicted_event": "excess_return_positive",
        "scoring_contract": "settle-v1",
        "confidence": 0.58,
        "invalidation": "a daily close more than 6% below the entry close",
        "risk_label": "high",
        "summary": "Funding has reset and spot demand is leading.",
        "disclaimer_id": "retail-v2",
    }
    return PublicSignal(**{**base, **over})


class FakeAuthority:
    """Reports an imprint for the root it is given, or for a root it is told to prefer."""

    def __init__(self, root: str | None = None) -> None:
        self._root = root

    async def stamp(self, root_hex: str) -> TimestampToken:
        stamped = root_hex if self._root is None else self._root
        return TimestampToken(
            tsa="https://tsa.example",
            imprint=imprint_for(stamped),
            gen_time=PUBLISHED,
            token=b"0\x03stub",
        )


async def _chain(count: int) -> tuple[MemoryPublicStore, PublicWriter]:
    store = MemoryPublicStore()
    writer = PublicWriter(store, key=KEY)
    await writer.start()
    for index in range(count):
        signal = public_signal(record_id=f"sig_{index:02d}")
        await writer.append(signal, internal_body_hash=f"{index + 1:064x}")
    return store, writer


def test_a_commitment_binds_the_body_hash_and_the_salt() -> None:
    salt = b"s" * 32

    first = commitment(INTERNAL_HASH, salt)

    assert first == commitment(INTERNAL_HASH, salt)
    assert first != commitment("b" * 64, salt)
    assert first != commitment(INTERNAL_HASH, b"t" * 32)
    with pytest.raises(ValueError, match="32 bytes"):
        commitment(INTERNAL_HASH, b"short")


async def test_the_salt_stays_out_of_the_served_body() -> None:
    store, writer = await _chain(1)

    row = (await store.read())[0]
    salt = await store.salt(row.public_seq)

    assert salt is not None
    assert salt not in row.body
    assert salt.hex().encode() not in row.body
    await writer.aclose()


async def test_the_writer_links_and_signs_each_record() -> None:
    store, writer = await _chain(2)

    first, second = await store.read()

    assert first.public_prev_hash is None
    assert second.public_prev_hash == first.body_hash
    assert KEY.public_key().verify(signing_preimage(second.body_hash, first.body_hash), second.signature)
    await writer.aclose()


async def test_the_chain_verifies_from_the_public_rows_alone() -> None:
    store, writer = await _chain(3)

    report = verify_public_chain(await store.read(), trusted={KEY.key_id: KEY.public_key()})

    assert report.ok, report.problems
    assert report.checked == 3
    await writer.aclose()


async def test_removing_a_record_breaks_the_chain() -> None:
    store, writer = await _chain(3)
    rows = await store.read()

    report = verify_public_chain([rows[0], rows[2]], trusted={KEY.key_id: KEY.public_key()})

    assert {"sequence", "link"} <= {problem.kind for problem in report.problems}
    await writer.aclose()


async def test_a_changed_body_is_reported() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    rows[1] = replace(rows[1], body=rows[1].body.replace(b"0.42", b"0.43"))

    kinds = [
        problem.kind for problem in verify_public_chain(rows, trusted={KEY.key_id: KEY.public_key()}).problems
    ]

    assert kinds[0] == "hash"
    await writer.aclose()


async def test_a_drifted_query_column_is_reported() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    rows[1] = replace(rows[1], internal_commitment="0" * 64, product="other")

    report = verify_public_chain(rows, trusted={KEY.key_id: KEY.public_key()})

    assert [problem.kind for problem in report.problems] == ["column", "column"]
    await writer.aclose()


async def test_an_untrusted_publication_key_is_reported() -> None:
    store, writer = await _chain(1)

    report = verify_public_chain(await store.read(), trusted={})

    assert [problem.kind for problem in report.problems] == ["unknown-key"]
    await writer.aclose()


async def test_stamping_attaches_a_proof_and_a_token_to_every_row() -> None:
    store, writer = await _chain(3)
    rows = await store.read()

    batch = await stamp_batch(rows, FakeAuthority())

    assert batch.root == merkle_root([row.body_hash for row in rows])
    for row in rows:
        await store.attach_stamp(row.public_seq, batch.proofs[row.public_seq], batch.token)

    stamped = await store.read()
    assert all(verify_row_stamp(row, root=batch.root) is None for row in stamped)
    await writer.aclose()


async def test_a_token_for_another_root_is_rejected() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    batch = await stamp_batch(rows, FakeAuthority(root="f" * 64))
    for row in rows:
        await store.attach_stamp(row.public_seq, batch.proofs[row.public_seq], batch.token)

    problem = verify_row_stamp((await store.read())[0], root=batch.root)

    assert problem is not None
    assert "does not cover" in problem.detail
    await writer.aclose()


async def test_a_proof_from_another_batch_is_rejected() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    batch = await stamp_batch(rows, FakeAuthority())
    await store.attach_stamp(rows[0].public_seq, (), batch.token)

    problem = verify_row_stamp((await store.read())[0], root=batch.root)

    assert problem is not None
    assert "proof does not reach" in problem.detail
    await writer.aclose()


async def test_a_record_that_was_never_stamped_is_reported() -> None:
    store, writer = await _chain(1)

    problem = verify_row_stamp((await store.read())[0], root="f" * 64)

    assert problem is not None
    assert "never timestamped" in problem.detail
    await writer.aclose()


def test_the_imprint_is_the_hash_of_the_root_text() -> None:
    root = "a" * 64

    assert imprint_for(root) == hashlib.sha256(root.encode("ascii")).hexdigest()


def test_a_token_round_trips_through_json() -> None:
    token = TimestampToken(
        tsa="https://tsa.example", imprint=imprint_for("a" * 64), gen_time=PUBLISHED, token=b"0\x03abc"
    )

    restored = token_from_json(json.loads(json.dumps(token_to_json(token))))

    assert restored == token


async def test_the_stored_body_is_the_signed_record() -> None:
    store = MemoryPublicStore()
    writer = PublicWriter(store, key=KEY)
    await writer.start()

    record = await writer.append(public_signal(), internal_body_hash=INTERNAL_HASH)

    row = (await store.read())[0]
    assert isinstance(record, PublicRecord)
    assert json.loads(row.body) == record.unsigned_body()
    assert row.signature == record.signature
    await writer.aclose()


class _GatedStore(MemoryPublicStore):
    """Blocks every append until the test opens the gate."""

    def __init__(self) -> None:
        super().__init__()
        self.gate = asyncio.Event()
        self.blocked = asyncio.Event()

    async def append(self, row: PublicRow, salt: bytes) -> None:
        self.blocked.set()
        await self.gate.wait()
        await super().append(row, salt)


async def test_a_cancelled_caller_does_not_kill_the_writer() -> None:
    store = _GatedStore()
    writer = PublicWriter(store, key=KEY)
    await writer.start()

    first = asyncio.create_task(writer.append(public_signal(), internal_body_hash="a" * 64))
    await store.blocked.wait()
    second = asyncio.create_task(
        writer.append(public_signal(record_id="sig_02"), internal_body_hash="b" * 64)
    )
    await asyncio.sleep(0)
    second.cancel()
    with pytest.raises(asyncio.CancelledError):
        await second

    store.gate.set()
    assert (await first).public_seq == 1

    third = await writer.append(public_signal(record_id="sig_03"), internal_body_hash="c" * 64)

    assert third.public_seq == 2
    await writer.aclose()


class _CommitsThenRaises(MemoryPublicStore):
    """Stores the row, then fails the way a dropped connection would."""

    fail_next = False

    async def append(self, row: PublicRow, salt: bytes) -> None:
        await super().append(row, salt)
        if self.fail_next:
            self.fail_next = False
            raise ConnectionError("the ack was lost")


async def test_an_append_that_committed_but_raised_does_not_stall_the_writer() -> None:
    store = _CommitsThenRaises()
    writer = PublicWriter(store, key=KEY)
    await writer.start()
    await writer.append(public_signal(), internal_body_hash="a" * 64)

    store.fail_next = True
    with pytest.raises(ConnectionError):
        await writer.append(public_signal(record_id="sig_02"), internal_body_hash="b" * 64)
    assert writer.head_seq == 1

    third = await writer.append(public_signal(record_id="sig_03"), internal_body_hash="c" * 64)

    assert third.public_seq == 3, "the stored but unacknowledged row keeps its seq"
    assert [row.public_seq for row in await store.read()] == [1, 2, 3]
    await writer.aclose()


async def _store_from(rows: list[PublicRow]) -> MemoryPublicStore:
    store = MemoryPublicStore()
    for row in rows:
        await store.append(row, salt=b"s" * 32)
    return store


async def test_start_refuses_a_tail_whose_signature_was_replaced() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    rows[1] = replace(rows[1], signature=KEY.sign(b"another decision"))
    broken = await _store_from(rows)

    with pytest.raises(PublicBrokenChain, match="signature"):
        await PublicWriter(broken, key=KEY).start()
    await writer.aclose()


async def test_start_refuses_a_tail_that_does_not_link() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    rows[1] = replace(rows[1], public_prev_hash="f" * 64)
    broken = await _store_from(rows)

    with pytest.raises(PublicBrokenChain, match="link"):
        await PublicWriter(broken, key=KEY).start()
    await writer.aclose()


def _rebranded(body: bytes, key_id: str) -> tuple[bytes, str]:
    """Rewrite the body's signer id and recompute its hash, keeping the old signature."""
    parsed = json.loads(body)
    parsed["signer_key_id"] = key_id
    forged = canonical_json_bytes(parsed)
    return forged, hashlib.sha256(forged).hexdigest()


async def test_start_refuses_a_tail_signed_by_an_untrusted_key() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    body, body_hash = _rebranded(rows[1].body, "rogue")
    rows[1] = replace(rows[1], body=body, body_hash=body_hash, signer_key_id="rogue")
    broken = await _store_from(rows)

    with pytest.raises(PublicBrokenChain, match="does not trust"):
        await PublicWriter(broken, key=KEY).start()
    await writer.aclose()


async def test_a_rotated_key_is_accepted_when_it_is_trusted() -> None:
    old = SigningKey.generate("pub-2026-11")
    store = MemoryPublicStore()
    first = PublicWriter(store, key=old)
    await first.start()
    await first.append(public_signal(), internal_body_hash="a" * 64)
    await first.aclose()

    new = SigningKey.generate("pub-2026-12")
    restarted = PublicWriter(store, key=new, trusted={old.key_id: old.public_key()})
    await restarted.start()
    record = await restarted.append(public_signal(record_id="sig_02"), internal_body_hash="b" * 64)

    assert record.public_seq == 2
    report = verify_public_chain(
        await store.read(),
        trusted={old.key_id: old.public_key(), new.key_id: new.public_key()},
    )
    assert report.ok, report.problems
    await restarted.aclose()


async def test_a_malformed_signature_is_reported_not_raised() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    rows[1] = replace(rows[1], signature="!")

    report = verify_public_chain(rows, trusted={KEY.key_id: KEY.public_key()})

    assert any(problem.kind == "signature" for problem in report.problems)
    await writer.aclose()


async def test_publication_time_drift_is_reported() -> None:
    store, writer = await _chain(2)
    rows = await store.read()
    rows[1] = replace(rows[1], published_at=rows[1].published_at + timedelta(days=30))

    report = verify_public_chain(rows, trusted={KEY.key_id: KEY.public_key()})

    assert any(problem.kind == "column" and "published_at" in problem.detail for problem in report.problems)
    await writer.aclose()
