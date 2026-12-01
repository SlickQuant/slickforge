# Changelog

## Unreleased

- WP0.1: repo bootstrap. uv project with `sim`/`rl`/`agents`/`hub` extras, ruff + mypy (strict for `core/`) + pytest config, `slickforge version` and `doctor`, LF enforcement, a ruff ban on wall-clock reads outside `core/clock.py`, a generated-file guard, CI on Linux, Windows and macOS.
- WP0.2: artifact schemas. Instrument and ContinuousFuture, Idea and Signal (scoring identity, settlement terms), PublicSignal/PublicRecord, TargetPortfolio (generation, account, hedge groups, L2 clearance), execution and risk records with per-scope kills. Frozen collections throughout, DecisionRecord with provenance inside a UTC-normalized signed body, `core/fixed.py` (1e8, half-even or exact), `slickforge schemas export --check`.
- WP0.3 part 1: ledger core. RFC 8785 canonical JSON, Ed25519 keys with rotation, the sealed body and `prev_hash || body_hash` chain, a single-task writer that refuses a broken tail, verification that reports drifted query columns, and Merkle roots with inclusion proofs.
- WP0.3 part 2: persistence. The `decision_records` table behind an UPDATE/DELETE/TRUNCATE trigger, a psycopg store, an Alembic migration that also renders offline, and `slickforge ledger verify` / `ledger merkle` (with `--prove`).
