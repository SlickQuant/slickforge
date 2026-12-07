"""The public chain: signed, timestamped records a customer can check (WP0.3).

Each row is a ``PublicRecord`` body signed with the publication key and linked to the row
before it. The only link to the internal ledger is ``H(internal_body_hash || salt)``, and
the salt stays in the core, so an auditor can be shown that a public record matches one
internal decision without the internal ledger leaving the building.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from slickforge.core.canonical import canonical_json_bytes
from slickforge.core.keys import SigningKey, VerifyKey
from slickforge.core.ledger.body import chain_link, signing_preimage
from slickforge.core.ledger.compare import same_instant, same_json
from slickforge.core.ledger.merkle import ProofStep, inclusion_proof, merkle_root, verify_inclusion
from slickforge.core.ledger.timestamp import TimestampAuthority, TimestampToken, verify_token
from slickforge.core.ledger.verify import Problem, VerifyReport
from slickforge.core.schemas.public import PublicRecord, PublicSignal

SALT_BYTES = 32
# A drifted query copy says nothing about the chain itself. An untrusted signer does: the
# writer cannot vouch for a record whose signature it cannot check.
_NOT_CHAIN_PROBLEMS = frozenset({"column"})


@dataclass(frozen=True, slots=True)
class PublicRow:
    public_seq: int
    body: bytes
    body_hash: str
    public_prev_hash: str | None
    internal_commitment: str
    signer_key_id: str
    signature: str
    product: str
    published_at: datetime
    batch_proof: tuple[ProofStep, ...] = ()
    stamp: TimestampToken | None = None


@dataclass(frozen=True, slots=True)
class BatchStamp:
    """One window's worth of rows, anchored together."""

    root: str
    token: TimestampToken
    proofs: Mapping[int, tuple[ProofStep, ...]] = field(default_factory=dict)


class PublicBrokenChain(RuntimeError):
    """The stored public tail does not hash to its own body_hash."""


class PublicWriterClosed(RuntimeError):
    """The writer stopped and takes no more records."""


def commitment(internal_body_hash: str, salt: bytes) -> str:
    if len(salt) != SALT_BYTES:
        raise ValueError(f"a salt is {SALT_BYTES} bytes")
    return hashlib.sha256(bytes.fromhex(internal_body_hash) + salt).hexdigest()


def seal_public(
    record: PublicRecord, *, prev_hash: str | None, key: SigningKey
) -> tuple[PublicRecord, bytes, str]:
    """Sign the record and return it with its canonical body bytes and hash."""
    body = canonical_json_bytes(record.unsigned_body())
    digest = hashlib.sha256(body).hexdigest()
    signature = key.sign(signing_preimage(digest, chain_link(prev_hash)))
    return record.model_copy(update={"signature": signature}), body, digest


def verify_public_chain(
    rows: Sequence[PublicRow],
    *,
    trusted: Mapping[str, VerifyKey],
    expect_prev: str | None = None,
) -> VerifyReport:
    """Check hashes, links and publication signatures against trusted keys, from the rows alone."""
    problems: list[Problem] = []
    expected_link = chain_link(expect_prev)
    previous_seq: int | None = None
    for row in rows:
        if previous_seq is not None and row.public_seq != previous_seq + 1:
            problems.append(Problem(row.public_seq, "sequence", f"follows {previous_seq}"))
        previous_seq = row.public_seq
        hash_ok = hashlib.sha256(row.body).hexdigest() == row.body_hash
        if not hash_ok:
            problems.append(Problem(row.public_seq, "hash", "the stored bytes do not hash to body_hash"))
        link = chain_link(row.public_prev_hash)
        if link != expected_link:
            problems.append(
                Problem(row.public_seq, "link", f"links to {link}, the chain expects {expected_link}")
            )
        expected_link = row.body_hash
        key = trusted.get(row.signer_key_id)
        if key is None:
            problems.append(Problem(row.public_seq, "unknown-key", f"no trusted key {row.signer_key_id!r}"))
        elif hash_ok and not _signature_ok(key, row, link):
            problems.append(
                Problem(row.public_seq, "signature", f"does not verify under {row.signer_key_id}")
            )
        problems.extend(_column_drift(row))
    return VerifyReport(
        checked=len(rows),
        first_seq=rows[0].public_seq if rows else None,
        last_seq=rows[-1].public_seq if rows else None,
        problems=tuple(problems),
    )


def verify_row_stamp(row: PublicRow, *, root: str) -> Problem | None:
    """Whether this row's proof reaches the batch root, and its token covers that root."""
    if row.stamp is None:
        return Problem(row.public_seq, "stamp", "the record was never timestamped")
    if not verify_inclusion(row.body_hash, row.batch_proof, root):
        return Problem(row.public_seq, "stamp", "the proof does not reach the batch root")
    detail = verify_token(row.stamp, root)
    if detail is not None:
        return Problem(row.public_seq, "stamp", detail)
    return None


def _signature_ok(key: VerifyKey, row: PublicRow, link: str) -> bool:
    try:
        return key.verify(signing_preimage(row.body_hash, link), row.signature)
    except ValueError:  # not base64: a finding, not a crash
        return False


def _column_drift(row: PublicRow) -> list[Problem]:
    """Query columns that disagree with the signed body (the body is the truth)."""
    try:
        parsed = json.loads(row.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        parsed = None
    body: Mapping[str, Any] = parsed if isinstance(parsed, Mapping) else {}
    columns: dict[str, Any] = {
        "public_seq": row.public_seq,
        "public_prev_hash": row.public_prev_hash,
        "internal_commitment": row.internal_commitment,
        "signer_key_id": row.signer_key_id,
        "product": row.product,
    }
    problems = [
        Problem(row.public_seq, "column", f"{name} disagrees with the body")
        for name, value in columns.items()
        if not same_json(value, body.get(name))
    ]
    if not same_instant(row.published_at, body.get("published_at")):
        problems.append(Problem(row.public_seq, "column", "published_at disagrees with the body"))
    return problems


async def stamp_batch(rows: Sequence[PublicRow], authority: TimestampAuthority) -> BatchStamp:
    """Anchor a batch: one Merkle root, one token, one inclusion proof per row."""
    if not rows:
        raise ValueError("a batch needs at least one record")
    hashes = [row.body_hash for row in rows]
    root = merkle_root(hashes)
    proofs = {row.public_seq: inclusion_proof(hashes, index) for index, row in enumerate(rows)}
    return BatchStamp(root=root, token=await authority.stamp(root), proofs=proofs)


class PublicStore:
    """What the writer and the stamp job need. Postgres lives in postgres_public.py."""

    async def tail(self) -> PublicRow | None:
        raise NotImplementedError

    async def append(self, row: PublicRow, salt: bytes) -> None:
        raise NotImplementedError

    async def read(self, start: int | None = None, end: int | None = None) -> list[PublicRow]:
        raise NotImplementedError

    async def salt(self, public_seq: int) -> bytes | None:
        raise NotImplementedError

    async def attach_stamp(self, public_seq: int, proof: Sequence[ProofStep], token: TimestampToken) -> None:
        raise NotImplementedError

    async def close(self) -> None:
        return None


@dataclass(slots=True)
class _Pending:
    signal: PublicSignal
    internal_body_hash: str
    future: asyncio.Future[PublicRecord]


class PublicWriter:
    """The single writer for the public chain, mirroring the internal one.

    It assigns ``public_seq``, links to the previous body hash, salts the internal
    commitment and signs. The timestamp is attached later by :func:`stamp_batch`, because
    a token needs a whole batch to anchor.
    """

    def __init__(
        self,
        store: PublicStore,
        *,
        key: SigningKey,
        trusted: Mapping[str, VerifyKey] | None = None,
    ) -> None:
        self._store = store
        self._key = key
        # Rotation leaves older records signed by keys this writer no longer holds. The
        # caller passes those public keys in, or a restart refuses the tail.
        self._trusted: dict[str, VerifyKey] = {key.key_id: key.public_key()}
        if trusted is not None:
            self._trusted.update(trusted)
        self._queue: asyncio.Queue[_Pending | None] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._head: PublicRow | None = None
        self._in_doubt: PublicRow | None = None  # its append raised, so it may be stored
        self._closed = False

    @property
    def head_seq(self) -> int:
        return 0 if self._head is None else self._head.public_seq

    async def start(self) -> None:
        """Load the tail, and refuse to extend a chain that is already broken."""
        if self._task is not None:
            return
        tail = await self._store.tail()
        if tail is not None:
            await self._check_tail(tail)
        if self._task is not None:  # another start() got here first
            return
        self._head = tail
        self._task = asyncio.create_task(self._run(), name="public-writer")

    async def append(self, signal: PublicSignal, *, internal_body_hash: str) -> PublicRecord:
        if self._task is None:
            raise RuntimeError("call start() before append()")
        if self._closed:
            raise PublicWriterClosed("the public writer is closed")
        future: asyncio.Future[PublicRecord] = asyncio.get_running_loop().create_future()
        await self._queue.put(_Pending(signal, internal_body_hash, future))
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
                    pending.future.set_exception(PublicWriterClosed("the writer stopped"))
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

    async def _check_tail(self, tail: PublicRow) -> None:
        """Hash, link and signature of the last two rows, before anything is appended."""
        low = max(tail.public_seq - 1, 1)
        rows = await self._store.read(low, tail.public_seq)
        if [row.public_seq for row in rows] != list(range(low, tail.public_seq + 1)):
            raise PublicBrokenChain(f"record {low} is missing")
        report = verify_public_chain(
            rows,
            trusted=self._trusted,
            expect_prev=None if rows[0].public_seq == 1 else rows[0].public_prev_hash,
        )
        for problem in report.problems:
            if problem.kind not in _NOT_CHAIN_PROBLEMS:
                if problem.kind == "unknown-key":
                    raise PublicBrokenChain(
                        f"record {problem.seq} is signed by a key this writer does not trust "
                        f"({problem.detail}); pass the old key in trusted= to accept it"
                    )
                raise PublicBrokenChain(f"record {problem.seq}: {problem.kind}: {problem.detail}")

    async def _current_head(self) -> PublicRow | None:
        """The stored tail, which has to be the row this writer left there."""
        tail = await self._store.tail()
        if _same_row(tail, self._head):
            return self._head
        if self._in_doubt is not None and _same_row(tail, self._in_doubt):
            self._head = tail  # the append raised after its row was committed
            return tail
        stored = "empty" if tail is None else f"at {tail.public_seq}"
        raise PublicBrokenChain(f"the stored chain is {stored}, not where record {self.head_seq} left it")

    async def _seal_next(self, pending: _Pending) -> PublicRecord:
        head = await self._current_head()
        salt = secrets.token_bytes(SALT_BYTES)
        seq = 1 if head is None else head.public_seq + 1
        record = PublicRecord(
            **pending.signal.model_dump(mode="json"),
            public_seq=seq,
            public_prev_hash=None if head is None else head.body_hash,
            internal_commitment=commitment(pending.internal_body_hash, salt),
            signer_key_id=self._key.key_id,
        )
        sealed, body, digest = seal_public(
            record, prev_hash=None if head is None else head.body_hash, key=self._key
        )
        row = PublicRow(
            public_seq=seq,
            body=body,
            body_hash=digest,
            public_prev_hash=sealed.public_prev_hash,
            internal_commitment=sealed.internal_commitment,
            signer_key_id=sealed.signer_key_id,
            signature=sealed.signature or "",
            product=sealed.product,
            published_at=sealed.published_at,
        )
        self._in_doubt = row
        await self._store.append(row, salt)
        self._head, self._in_doubt = row, None
        return sealed


def _same_row(left: PublicRow | None, right: PublicRow | None) -> bool:
    return _chain_fields(left) == _chain_fields(right)


def _chain_fields(row: PublicRow | None) -> tuple[Any, ...]:
    """What the chain rests on. The proof and the stamp are attached later, so they stay out."""
    if row is None:
        return ()
    return (row.public_seq, row.body, row.body_hash, row.public_prev_hash, row.signature)


class MemoryPublicStore(PublicStore):
    """The whole chain in dicts, for tests and drills."""

    def __init__(self) -> None:
        self._rows: dict[int, PublicRow] = {}
        self._salts: dict[int, bytes] = {}
        self._lock = asyncio.Lock()

    async def tail(self) -> PublicRow | None:
        return self._rows[max(self._rows)] if self._rows else None

    async def append(self, row: PublicRow, salt: bytes) -> None:
        async with self._lock:
            if row.public_seq in self._rows:
                raise ValueError(f"public_seq {row.public_seq} is already in the chain")
            if self._rows and row.public_seq <= max(self._rows):
                raise ValueError(f"public_seq {row.public_seq} is behind the tail")
            self._rows[row.public_seq] = row
            self._salts[row.public_seq] = salt

    async def read(self, start: int | None = None, end: int | None = None) -> list[PublicRow]:
        low = 1 if start is None else start
        return [self._rows[seq] for seq in sorted(self._rows) if seq >= low and (end is None or seq <= end)]

    async def salt(self, public_seq: int) -> bytes | None:
        return self._salts.get(public_seq)

    async def attach_stamp(self, public_seq: int, proof: Sequence[ProofStep], token: TimestampToken) -> None:
        row = self._rows.get(public_seq)
        if row is None:
            raise KeyError(public_seq)
        self._rows[public_seq] = replace(row, batch_proof=tuple(proof), stamp=token)

    async def close(self) -> None:
        return None
