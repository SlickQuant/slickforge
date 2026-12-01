"""The ``decision_records`` table, in one place: Alembic and the tests both apply it.

Identifiers are validated here rather than interpolated from config, because the table
name reaches SQL text and parameter binding cannot protect an identifier.
"""

from __future__ import annotations

import re
from typing import Any

_IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]{0,62}")
_HEX64 = "'^[0-9a-f]{64}$'"


def identifier(name: str) -> str:
    if not _IDENTIFIER.fullmatch(name):  # match() with "$" lets a trailing newline through
        raise ValueError(f"{name!r} is not a safe SQL identifier")
    return f'"{name}"'


def qualified(schema_name: str, table: str) -> str:
    return f"{identifier(schema_name)}.{identifier(table)}"


def statements(schema_name: str = "public", table: str = "decision_records") -> list[str]:
    target = qualified(schema_name, table)
    function = qualified(schema_name, f"{table}_append_only")
    trigger = identifier(f"{table}_append_only")
    truncate_trigger = identifier(f"{table}_no_truncate")
    return [
        f"""
        CREATE TABLE IF NOT EXISTS {target} (
            seq bigint PRIMARY KEY CHECK (seq >= 1),
            body bytea NOT NULL CHECK (octet_length(body) > 0),
            body_hash text NOT NULL CHECK (body_hash ~ {_HEX64}),
            prev_hash text CHECK (prev_hash IS NULL OR prev_hash ~ {_HEX64}),
            signature text NOT NULL,
            kind text NOT NULL,
            as_of timestamptz NOT NULL,
            written_at timestamptz NOT NULL,
            payload jsonb NOT NULL,
            meta jsonb NOT NULL,
            model_ids text[] NOT NULL DEFAULT '{{}}',
            prompt_hash text CHECK (prompt_hash IS NULL OR prompt_hash ~ {_HEX64}),
            data_snapshot_id text CHECK (data_snapshot_id IS NULL OR data_snapshot_id ~ {_HEX64}),
            signer_key_id text
        )
        """.strip(),
        f"CREATE INDEX IF NOT EXISTS {identifier(table + '_written_at_idx')} ON {target} (written_at)",
        f"CREATE INDEX IF NOT EXISTS {identifier(table + '_kind_idx')} ON {target} (kind)",
        f"CREATE INDEX IF NOT EXISTS {identifier(table + '_snapshot_idx')} ON {target} (data_snapshot_id)",
        f"""
        CREATE OR REPLACE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ' is append-only';
        END
        $$
        """.strip(),
        f"DROP TRIGGER IF EXISTS {trigger} ON {target}",
        f"""
        CREATE TRIGGER {trigger} BEFORE UPDATE OR DELETE ON {target}
        FOR EACH ROW EXECUTE FUNCTION {function}()
        """.strip(),
        # Row triggers do not fire on TRUNCATE, which would empty the ledger in one statement.
        f"DROP TRIGGER IF EXISTS {truncate_trigger} ON {target}",
        f"""
        CREATE TRIGGER {truncate_trigger} BEFORE TRUNCATE ON {target}
        FOR EACH STATEMENT EXECUTE FUNCTION {function}()
        """.strip(),
    ]


def drop_statements(schema_name: str = "public", table: str = "decision_records") -> list[str]:
    target = qualified(schema_name, table)
    function = qualified(schema_name, f"{table}_append_only")
    return [f"DROP TABLE IF EXISTS {target} CASCADE", f"DROP FUNCTION IF EXISTS {function}() CASCADE"]


def apply(bind: Any) -> None:
    """Run the DDL through a SQLAlchemy connection, which is what Alembic hands over."""
    run = getattr(bind, "exec_driver_sql", None) or bind.execute
    for statement in statements():
        run(statement)
