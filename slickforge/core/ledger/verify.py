"""Verifying stored records (WP0.3).

Every hash is recomputed from the stored bytes, links and signatures are checked against
trusted keys, and a query column that disagrees with its body is reported. Bodies are
never rebuilt from the pydantic models: a field added to a schema since would change the
bytes and make an honest old record look forged.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from slickforge.core.keys import VerifyKey
from slickforge.core.ledger.body import chain_link, signing_preimage
from slickforge.core.ledger.store import LedgerStore, StoredRecord
from slickforge.core.schemas.types import to_utc

_META_COLUMNS = frozenset({"model_ids", "prompt_hash", "data_snapshot_id", "signer_key_id"})
_INSTANT_COLUMNS = frozenset({"as_of", "written_at"})


@dataclass(frozen=True, slots=True)
class Problem:
    seq: int
    kind: str  # sequence, hash, link, signature, unknown-key, body or column
    detail: str


@dataclass(frozen=True, slots=True)
class VerifyReport:
    checked: int
    first_seq: int | None
    last_seq: int | None
    problems: tuple[Problem, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


def verify_records(
    records: Sequence[StoredRecord],
    *,
    trusted: Mapping[str, VerifyKey],
    expect_prev: str | None = None,
    first: int | None = None,
    last: int | None = None,
) -> VerifyReport:
    """Check a run of records. ``expect_prev`` is the hash the first one should link to.

    ``first`` and ``last`` are the seqs the run has to start and end on. Without them a
    record missing from either end leaves no gap to notice.
    """
    problems: list[Problem] = []
    if first is not None and (not records or records[0].seq != first):
        problems.append(Problem(first, "sequence", "missing: the run should start here"))
    if last is not None and (not records or records[-1].seq != last):
        problems.append(Problem(last, "sequence", "missing: the run should end here"))
    expected_link = chain_link(expect_prev)
    previous_seq: int | None = None
    for stored in records:
        if previous_seq is not None and stored.seq != previous_seq + 1:
            problems.append(Problem(stored.seq, "sequence", f"follows {previous_seq}"))
        previous_seq = stored.seq
        hash_ok = stored.hash_ok
        if not hash_ok:
            problems.append(Problem(stored.seq, "hash", "the stored bytes do not hash to body_hash"))
        link = chain_link(stored.prev_hash)
        if link != expected_link:
            problems.append(
                Problem(stored.seq, "link", f"links to {link}, the chain expects {expected_link}")
            )
        expected_link = stored.body_hash
        body = _body(stored, problems)
        if body is None:
            continue
        if body.get("seq") != stored.seq:
            problems.append(Problem(stored.seq, "column", f"seq column is {stored.seq}"))
        key_id = _signer_key_id(body)
        key = trusted.get(key_id) if key_id is not None else None
        if key is None:
            problems.append(Problem(stored.seq, "unknown-key", f"no trusted key {key_id!r}"))
        elif hash_ok and not _signature_ok(key, stored, link):
            problems.append(Problem(stored.seq, "signature", f"does not verify under {key_id}"))
        problems.extend(_column_drift(stored, body))
    return VerifyReport(
        checked=len(records),
        first_seq=records[0].seq if records else None,
        last_seq=records[-1].seq if records else None,
        problems=tuple(problems),
    )


async def verify_range(
    store: LedgerStore,
    *,
    trusted: Mapping[str, VerifyKey],
    start: int | None = None,
    end: int | None = None,
) -> VerifyReport:
    """Verify ``start..end`` (default: all of it), including that those records exist."""
    first = max(start or 1, 1)
    previous = await store.read(first - 1, first - 1) if first > 1 else []
    records = await store.read(first, end)
    # An open-ended run that begins right after the tail has nothing to check yet.
    nothing_yet = not records and end is None and (first == 1 or bool(previous))
    return verify_records(
        records,
        trusted=trusted,
        expect_prev=previous[0].body_hash if previous else None,
        first=None if nothing_yet else first,
        last=end,
    )


def _signature_ok(key: VerifyKey, stored: StoredRecord, link: str) -> bool:
    try:
        return key.verify(signing_preimage(stored.body_hash, link), stored.signature)
    except ValueError:  # not base64, or a link that is not ASCII: a finding, not a crash
        return False


def _body(stored: StoredRecord, problems: list[Problem]) -> dict[str, Any] | None:
    try:
        parsed = json.loads(stored.body)
    except (ValueError, RecursionError):  # ValueError also covers bad UTF-8 and huge integers
        problems.append(Problem(stored.seq, "body", "the stored bytes are not JSON"))
        return None
    if not isinstance(parsed, dict):
        problems.append(Problem(stored.seq, "body", "the body is not a JSON object"))
        return None
    return parsed


def _signer_key_id(body: Mapping[str, Any]) -> str | None:
    meta = body.get("meta")
    key_id = meta.get("signer_key_id") if isinstance(meta, Mapping) else None
    return key_id if isinstance(key_id, str) else None


def _column_drift(stored: StoredRecord, body: Mapping[str, Any]) -> list[Problem]:
    meta = body.get("meta")
    meta_map = meta if isinstance(meta, Mapping) else {}
    problems: list[Problem] = []
    for name, value in stored.columns.items():
        expected = meta_map.get(name) if name in _META_COLUMNS else body.get(name)
        same = _same_instant if name in _INSTANT_COLUMNS else _same_json
        if not same(value, expected):
            problems.append(Problem(stored.seq, "column", f"{name} disagrees with the body"))
    return problems


def _same_json(left: Any, right: Any) -> bool:
    """Equality as RFC 8785 sees it: every number is a double, and true is not 1.

    jsonb hands 1e23 back as the integer 10**23, which Python does not call equal to 1e23.
    """
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, int | float) and isinstance(right, int | float):
        return _double(left) == _double(right)
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return left.keys() == right.keys() and all(_same_json(left[key], right[key]) for key in left)
    if isinstance(left, list | tuple) and isinstance(right, list | tuple):
        return len(left) == len(right) and all(map(_same_json, left, right))
    return bool(left == right)


def _double(value: float) -> float:
    try:
        return float(value)
    except OverflowError:  # an integer past the largest double, which no body can hold
        return math.nan


def _same_instant(left: Any, right: Any) -> bool:
    try:
        return _instant(left) == _instant(right)
    except (TypeError, ValueError):
        return False


def _instant(value: Any) -> datetime:
    if isinstance(value, datetime):
        return to_utc(value)
    if isinstance(value, str):
        return to_utc(datetime.fromisoformat(value))
    raise TypeError(f"{type(value).__name__} is not a timestamp")
