"""The single writer that owns the chain head (WP0.3).

Producers call :meth:`LedgerWriter.append` from anywhere. One task seals and stores them
in queue order, so the sequence stays gapless and two records can never share a prev_hash.
``written_at`` comes from the caller because the clock ban keeps this module off the wall
clock, and WP0.4 supplies the injected Clock callers will use.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from slickforge.core.keys import SigningKey
from slickforge.core.ledger.body import seal
from slickforge.core.ledger.store import LedgerStore, StoredRecord
from slickforge.core.ledger.verify import verify_records
from slickforge.core.schemas.ledger import DecisionRecord, RecordKind, RecordMeta

# A drifted query copy or a rotated-out key says nothing about the chain itself.
_NOT_CHAIN_PROBLEMS = frozenset({"column", "unknown-key"})


class LedgerBrokenChain(RuntimeError):
    """The stored tail does not hash or link to what came before it."""


class LedgerWriterClosed(RuntimeError):
    """The writer was closed and takes no more records."""


@dataclass(slots=True)
class _Pending:
    kind: RecordKind
    payload: Mapping[str, Any]
    as_of: datetime
    written_at: datetime
    meta: RecordMeta | None
    future: asyncio.Future[DecisionRecord]


class LedgerWriter:
    def __init__(self, store: LedgerStore, *, key: SigningKey) -> None:
        self._store = store
        self._key = key
        self._queue: asyncio.Queue[_Pending | None] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._head: StoredRecord | None = None
        self._in_doubt: StoredRecord | None = None  # its append raised, so it may be stored
        self._closed = False

    @property
    def head_seq(self) -> int:
        return 0 if self._head is None else self._head.seq

    async def start(self) -> None:
        """Load the tail, and refuse to write on a chain that is already broken."""
        if self._task is not None:
            return
        tail = await self._store.tail()
        if tail is not None:
            await self._check_tail(tail)
        if self._task is not None:  # another start() got here first
            return
        self._head = tail
        self._task = asyncio.create_task(self._run(), name="ledger-writer")

    async def append(
        self,
        kind: RecordKind,
        payload: Mapping[str, Any],
        *,
        as_of: datetime,
        written_at: datetime,
        meta: RecordMeta | None = None,
    ) -> DecisionRecord:
        if self._task is None:
            raise RuntimeError("call start() before append()")
        if self._closed:
            raise LedgerWriterClosed("the writer is closed")
        future: asyncio.Future[DecisionRecord] = asyncio.get_running_loop().create_future()
        await self._queue.put(_Pending(kind, payload, as_of, written_at, meta, future))
        return await future

    async def aclose(self) -> None:
        """Store everything queued, then stop. Cancelling this does not cancel the writer."""
        if self._task is None:
            return
        if not self._closed:
            self._closed = True
            await self._queue.put(None)
        await asyncio.wait({self._task})
        if not self._task.cancelled():
            self._task.result()

    async def _run(self) -> None:
        pending: _Pending | None = None
        try:
            while (pending := await self._queue.get()) is not None:
                if not pending.future.done():  # a caller that gave up gets no record
                    await self._answer(pending)
        finally:
            # Only a cancelled task leaves callers behind, and they must not wait forever.
            self._closed = True
            while pending is not None or not self._queue.empty():
                if pending is not None and not pending.future.done():
                    pending.future.set_exception(LedgerWriterClosed("the writer stopped"))
                pending = None if self._queue.empty() else self._queue.get_nowait()

    async def _answer(self, pending: _Pending) -> None:
        """Settle the future. One cancelled while its record was stored takes no result."""
        try:
            record = await self._seal_next(pending)
        except Exception as exc:  # the caller sees the error; the chain stays as it was
            if not pending.future.done():
                pending.future.set_exception(exc)
        else:
            if not pending.future.done():
                pending.future.set_result(record)

    async def _check_tail(self, tail: StoredRecord) -> None:
        low = max(tail.seq - 1, 1)
        records = await self._store.read(low, tail.seq)
        if [record.seq for record in records] != list(range(low, tail.seq + 1)):
            raise LedgerBrokenChain(f"record {low} is missing")
        report = verify_records(
            records,
            trusted={self._key.key_id: self._key.public_key()},
            expect_prev=None if records[0].seq == 1 else records[0].prev_hash,
        )
        for problem in report.problems:
            if problem.kind not in _NOT_CHAIN_PROBLEMS:
                raise LedgerBrokenChain(f"record {problem.seq}: {problem.kind}: {problem.detail}")

    async def _current_head(self) -> StoredRecord | None:
        """The stored tail, which has to be the record this writer left there."""
        tail = await self._store.tail()
        if _same_record(tail, self._head):
            return self._head
        if self._in_doubt is not None and _same_record(tail, self._in_doubt):
            self._head = tail  # the append raised after its record was committed
            return tail
        stored = "empty" if tail is None else f"at {tail.seq}"
        raise LedgerBrokenChain(f"the stored chain is {stored}, not where record {self.head_seq} left it")

    async def _seal_next(self, pending: _Pending) -> DecisionRecord:
        head = await self._current_head()
        record = DecisionRecord(
            seq=1 if head is None else head.seq + 1,
            kind=pending.kind,
            as_of=pending.as_of,
            written_at=pending.written_at,
            payload=dict(pending.payload),
            meta=self._stamp(pending.meta),
        )
        sealed = seal(record, prev_hash=None if head is None else head.body_hash, key=self._key)
        stored = StoredRecord.from_sealed(sealed)
        self._in_doubt = stored
        await self._store.append(stored)
        self._head, self._in_doubt = stored, None
        return sealed.record

    def _stamp(self, meta: RecordMeta | None) -> RecordMeta:
        """Name the key that actually signs, and refuse a meta that names another."""
        named = None if meta is None else meta.signer_key_id
        if named is not None and named != self._key.key_id:
            raise ValueError(f"meta names {named!r}, but this writer signs with {self._key.key_id!r}")
        if meta is None:
            return RecordMeta(signer_key_id=self._key.key_id)
        return meta.model_copy(update={"signer_key_id": self._key.key_id})


def _same_record(left: StoredRecord | None, right: StoredRecord | None) -> bool:
    return _chain_fields(left) == _chain_fields(right)


def _chain_fields(record: StoredRecord | None) -> tuple[Any, ...]:
    """What the chain rests on. The query columns are copies, so they stay out."""
    if record is None:
        return ()
    return (record.seq, record.body, record.body_hash, record.prev_hash, record.signature)
