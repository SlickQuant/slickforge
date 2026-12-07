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


def public_statements(schema_name: str = "public") -> list[str]:
    """The public chain: nothing disappears, and only the timestamp may be attached."""
    records = qualified(schema_name, "public_records")
    salts = qualified(schema_name, "public_salts")
    function = qualified(schema_name, "public_records_guard")
    trigger = identifier("public_records_guard")
    truncate_trigger = identifier("public_records_no_truncate")
    return [
        f"""
        CREATE TABLE IF NOT EXISTS {records} (
            public_seq bigint PRIMARY KEY CHECK (public_seq >= 1),
            body bytea NOT NULL CHECK (octet_length(body) > 0),
            body_hash text NOT NULL CHECK (body_hash ~ {_HEX64}),
            public_prev_hash text CHECK (public_prev_hash IS NULL OR public_prev_hash ~ {_HEX64}),
            internal_commitment text NOT NULL CHECK (internal_commitment ~ {_HEX64}),
            signer_key_id text NOT NULL,
            signature text NOT NULL,
            product text NOT NULL,
            published_at timestamptz NOT NULL,
            batch_proof jsonb NOT NULL DEFAULT '[]',
            timestamp_token jsonb,
            stamped_at timestamptz
        )
        """.strip(),
        f"CREATE INDEX IF NOT EXISTS {identifier('public_records_product_idx')} "
        f"ON {records} (product, published_at)",
        f"""
        CREATE TABLE IF NOT EXISTS {salts} (
            public_seq bigint PRIMARY KEY REFERENCES {records} (public_seq) ON DELETE RESTRICT,
            salt bytea NOT NULL CHECK (octet_length(salt) = 32)
        )
        """.strip(),
        f"""
        CREATE OR REPLACE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP <> 'UPDATE' THEN
                RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ' cannot lose rows';
            END IF;
            IF NEW.body IS DISTINCT FROM OLD.body
               OR NEW.body_hash IS DISTINCT FROM OLD.body_hash
               OR NEW.public_seq <> OLD.public_seq
               OR NEW.public_prev_hash IS DISTINCT FROM OLD.public_prev_hash
               OR NEW.internal_commitment IS DISTINCT FROM OLD.internal_commitment
               OR NEW.signature IS DISTINCT FROM OLD.signature
               OR NEW.signer_key_id IS DISTINCT FROM OLD.signer_key_id
               OR NEW.product IS DISTINCT FROM OLD.product
               OR NEW.published_at IS DISTINCT FROM OLD.published_at
            THEN
                RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ': only the timestamp can change';
            END IF;
            RETURN NEW;
        END
        $$
        """.strip(),
        f"DROP TRIGGER IF EXISTS {trigger} ON {records}",
        f"""
        CREATE TRIGGER {trigger} BEFORE UPDATE OR DELETE ON {records}
        FOR EACH ROW EXECUTE FUNCTION {function}()
        """.strip(),
        f"DROP TRIGGER IF EXISTS {truncate_trigger} ON {records}",
        f"""
        CREATE TRIGGER {truncate_trigger} BEFORE TRUNCATE ON {records}
        FOR EACH STATEMENT EXECUTE FUNCTION {function}()
        """.strip(),
    ]


def public_drop_statements(schema_name: str = "public") -> list[str]:
    records = qualified(schema_name, "public_records")
    salts = qualified(schema_name, "public_salts")
    function = qualified(schema_name, "public_records_guard")
    return [
        f"DROP TABLE IF EXISTS {salts} CASCADE",
        f"DROP TABLE IF EXISTS {records} CASCADE",
        f"DROP FUNCTION IF EXISTS {function}() CASCADE",
    ]


def apply(bind: Any) -> None:
    """Run the DDL through a SQLAlchemy connection, which is what Alembic hands over."""
    run = getattr(bind, "exec_driver_sql", None) or bind.execute
    for statement in statements():
        run(statement)
