"""RFC 3161 timestamps, behind one small interface (WP0.3).

What gets stamped is the ASCII hex of a batch's Merkle root, so the imprint is
``sha256(root_hex)`` and anyone can recompute it. The DER token is stored verbatim next
to the imprint: parsing and checking the authority's own signature inside that blob is
the authority adapter's job, and verification here only compares the imprint it reports.

An adapter that fabricates an imprint would pass :func:`verify_token`, which is why the
record keeps the raw token. WP4.2 re-verifies it against the authority's certificate when
it serves proofs.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

_ALGORITHM = "sha256"


@dataclass(frozen=True, slots=True)
class TimestampToken:
    tsa: str
    imprint: str  # hex sha256 of the stamped bytes
    gen_time: datetime
    token: bytes  # the DER blob, as the authority returned it
    algorithm: str = _ALGORITHM


@runtime_checkable
class TimestampAuthority(Protocol):
    """One method: hand it a root, get a token. The adapter owns the HTTP and ASN.1."""

    async def stamp(self, root_hex: str) -> TimestampToken: ...


def imprint_for(root_hex: str) -> str:
    """The digest an authority has to report for this batch root."""
    return hashlib.sha256(root_hex.encode("ascii")).hexdigest()


def verify_token(token: TimestampToken, root_hex: str) -> str | None:
    """None when the token covers this root, otherwise why it does not."""
    if token.algorithm != _ALGORITHM:
        return f"token uses {token.algorithm}, not {_ALGORITHM}"
    expected = imprint_for(root_hex)
    if token.imprint != expected:
        return "the token does not cover this batch root"
    return None


def token_to_json(token: TimestampToken) -> dict[str, Any]:
    """The shape stored in the ``timestamp_token`` column."""
    return {
        "tsa": token.tsa,
        "algorithm": token.algorithm,
        "imprint": token.imprint,
        "gen_time": token.gen_time.isoformat(),
        "token": base64.b64encode(token.token).decode("ascii"),
    }


def token_from_json(data: Mapping[str, Any]) -> TimestampToken:
    return TimestampToken(
        tsa=str(data["tsa"]),
        imprint=str(data["imprint"]),
        gen_time=_aware(str(data["gen_time"])),
        token=base64.b64decode(str(data["token"])),
        algorithm=str(data["algorithm"]),
    )


def _aware(text: str) -> datetime:
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError(f"{text!r} has no timezone")
    return parsed
