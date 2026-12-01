"""Shared setup for the ledger tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from slickforge.core.keys import SigningKey
from slickforge.core.ledger import LedgerWriter, MemoryLedgerStore

NOW = datetime(2026, 12, 1, 21, 15, tzinfo=UTC)


def lesson(text: str) -> dict[str, Any]:
    return {"text": text}


async def start_writer(
    *, key_id: str = "ledger-test", store: MemoryLedgerStore | None = None, records: int = 0
) -> tuple[LedgerWriter, MemoryLedgerStore, SigningKey]:
    ledger_store = store if store is not None else MemoryLedgerStore()
    key = SigningKey.generate(key_id)
    writer = LedgerWriter(ledger_store, key=key)
    await writer.start()
    for index in range(records):
        await writer.append("lesson", lesson(f"lesson {index}"), as_of=NOW, written_at=NOW)
    return writer, ledger_store, key
