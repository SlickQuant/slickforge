"""Sealing: canonical body bytes, the chain link and the signature."""

from __future__ import annotations

import hashlib
import json

from slickforge.core.keys import SigningKey
from slickforge.core.ledger import GENESIS, seal, signing_preimage
from slickforge.core.schemas import DecisionRecord, RecordMeta
from tests.unit.ledger_helpers import NOW, lesson

KEY = SigningKey.generate("ledger-a")


def _record(seq: int = 1) -> DecisionRecord:
    return DecisionRecord(
        seq=seq, kind="lesson", as_of=NOW, written_at=NOW, payload=lesson("a digestible lesson")
    )


def test_seal_fills_the_derived_fields() -> None:
    sealed = seal(_record(), prev_hash=None, key=KEY)

    assert sealed.record.body_hash == sealed.body_hash
    assert sealed.record.signature == sealed.signature
    assert sealed.record.prev_hash is None
    assert sealed.link == GENESIS


def test_the_signature_covers_the_hash_and_the_link() -> None:
    sealed = seal(_record(), prev_hash=None, key=KEY)

    assert KEY.public_key().verify(signing_preimage(sealed.body_hash, GENESIS), sealed.signature)
    assert not KEY.public_key().verify(signing_preimage(sealed.body_hash, "f" * 64), sealed.signature)


def test_the_body_is_the_canonical_form_of_the_unsigned_record() -> None:
    sealed = seal(_record(), prev_hash=None, key=KEY)

    assert json.loads(sealed.body) == _record().unsigned_body()
    assert sealed.body_hash == hashlib.sha256(sealed.body).hexdigest()


def test_the_body_has_no_whitespace_between_members() -> None:
    sealed = seal(_record(), prev_hash=None, key=KEY)

    assert b": " not in sealed.body
    assert b", " not in sealed.body
    assert b"\n" not in sealed.body


def test_sealing_the_same_record_twice_gives_the_same_bytes_and_signature() -> None:
    first = seal(_record(), prev_hash=None, key=KEY)
    second = seal(_record(), prev_hash=None, key=KEY)

    assert first.body == second.body
    assert first.body_hash == second.body_hash
    assert first.signature == second.signature  # Ed25519 is deterministic


def test_the_second_record_links_to_the_first() -> None:
    first = seal(_record(1), prev_hash=None, key=KEY)
    second = seal(_record(2), prev_hash=first.body_hash, key=KEY)

    assert second.record.prev_hash == first.body_hash
    assert second.link == first.body_hash


def test_provenance_is_inside_the_body_and_derived_fields_are_not() -> None:
    record = DecisionRecord(
        seq=1,
        kind="lesson",
        as_of=NOW,
        written_at=NOW,
        payload=lesson("x"),
        meta=RecordMeta(model_ids=("claude-sonnet-5-5",), signer_key_id="ledger-a"),
    )

    body = json.loads(seal(record, prev_hash=None, key=KEY).body)

    assert body["meta"]["model_ids"] == ["claude-sonnet-5-5"]
    assert not {"body_hash", "prev_hash", "signature"} & set(body)
