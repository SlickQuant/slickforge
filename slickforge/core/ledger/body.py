"""Sealing a DecisionRecord: canonical body, hash chain and signature (WP0.3).

The link is ``prev_hash || body_hash`` and the signature covers that same pair. Both are
64-character hex, so the concatenation has exactly one reading and no length prefix is
needed. The first record keeps ``prev_hash`` null and links to :data:`GENESIS`.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from slickforge.core.canonical import canonical_json_bytes
from slickforge.core.keys import SigningKey
from slickforge.core.schemas.ledger import DecisionRecord

GENESIS = "0" * 64


@dataclass(frozen=True, slots=True)
class SealedRecord:
    record: DecisionRecord
    body: bytes
    body_hash: str
    link: str  # the resolved prev_hash, GENESIS for the first record
    signature: str


def chain_link(prev_hash: str | None) -> str:
    return GENESIS if prev_hash is None else prev_hash


def signing_preimage(body_hash: str, link: str) -> bytes:
    return (body_hash + link).encode("ascii")


def seal(record: DecisionRecord, *, prev_hash: str | None, key: SigningKey) -> SealedRecord:
    """Fill ``body_hash``, ``prev_hash`` and ``signature`` on a copy of the record."""
    body = canonical_json_bytes(record.unsigned_body())
    digest = hashlib.sha256(body).hexdigest()
    link = chain_link(prev_hash)
    signature = key.sign(signing_preimage(digest, link))
    sealed = record.model_copy(update={"body_hash": digest, "prev_hash": prev_hash, "signature": signature})
    return SealedRecord(record=sealed, body=body, body_hash=digest, link=link, signature=signature)
