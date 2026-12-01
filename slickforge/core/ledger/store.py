"""Persistence for sealed records, behind one interface (WP0.3).

``body`` is authoritative. ``columns`` is a copy for queries, and verification reports a
column that disagrees with its body rather than trusting it. The Postgres store arrives
with its migration. The unit tests run against the in-memory store.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from slickforge.core.ledger.body import SealedRecord
from slickforge.core.schemas.types import thaw, to_utc

# Columns copied out of the body: the SQL table stores each as its own typed column, and
# a few are promoted out of meta so the ledger can be queried by model or snapshot.
COLUMN_NAMES = (
    "kind",
    "as_of",
    "written_at",
    "payload",
    "meta",
    "model_ids",
    "prompt_hash",
    "data_snapshot_id",
    "signer_key_id",
)


@dataclass(frozen=True, slots=True)
class StoredRecord:
    seq: int
    body: bytes
    body_hash: str
    prev_hash: str | None
    signature: str
    columns: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_sealed(cls, sealed: SealedRecord) -> StoredRecord:
        record = sealed.record
        columns: dict[str, Any] = {
            "kind": record.kind,
            "as_of": record.as_of,
            "written_at": record.written_at,
            "payload": thaw(record.payload),
            "meta": record.meta.model_dump(mode="json"),
            "model_ids": list(record.meta.model_ids),
            "prompt_hash": record.meta.prompt_hash,
            "data_snapshot_id": record.meta.data_snapshot_id,
            "signer_key_id": record.meta.signer_key_id,
        }
        return cls(
            seq=record.seq,
            body=sealed.body,
            body_hash=sealed.body_hash,
            prev_hash=record.prev_hash,
            signature=sealed.signature,
            columns=columns,
        )

    @property
    def hash_ok(self) -> bool:
        return hashlib.sha256(self.body).hexdigest() == self.body_hash


@runtime_checkable
class LedgerStore(Protocol):
    """Append-only. Nothing here can rewrite or delete a record."""

    async def tail(self) -> StoredRecord | None: ...

    async def append(self, record: StoredRecord) -> None: ...

    async def read(self, start: int | None = None, end: int | None = None) -> list[StoredRecord]: ...

    async def read_written_between(self, start: datetime, end: datetime) -> list[StoredRecord]: ...

    async def close(self) -> None: ...


class MemoryLedgerStore:
    """The whole chain in a dict. Fast enough for tests and crash drills."""

    def __init__(self) -> None:
        self._records: dict[int, StoredRecord] = {}  # append keeps it in seq order

    def _last(self) -> StoredRecord | None:
        return next(reversed(self._records.values()), None)

    async def tail(self) -> StoredRecord | None:
        return self._last()

    async def append(self, record: StoredRecord) -> None:
        if record.seq in self._records:
            raise ValueError(f"seq {record.seq} is already in the ledger")
        last = self._last()
        if last is not None and record.seq < last.seq:
            raise ValueError(f"seq {record.seq} is behind the tail")
        self._records[record.seq] = record

    async def read(self, start: int | None = None, end: int | None = None) -> list[StoredRecord]:
        return [
            record
            for seq, record in self._records.items()
            if (start is None or seq >= start) and (end is None or seq <= end)
        ]

    async def read_written_between(self, start: datetime, end: datetime) -> list[StoredRecord]:
        return [record for record in await self.read() if start <= _written_at(record) < end]

    async def close(self) -> None:
        return None


def _written_at(record: StoredRecord) -> datetime:
    value = record.columns.get("written_at")
    if not isinstance(value, datetime):
        raise TypeError("a stored record must carry a written_at column")
    return to_utc(value)
