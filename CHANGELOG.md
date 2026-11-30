# Changelog

## Unreleased

- WP0.1: repo bootstrap. uv project with `sim`/`rl`/`agents`/`hub` extras, ruff + mypy (strict for `core/`) + pytest config, `slickforge version` and `doctor`, LF enforcement, a ruff ban on wall-clock reads outside `core/clock.py`, a generated-file guard, CI on Linux, Windows and macOS.
- WP0.2: artifact schemas. Instrument and ContinuousFuture, Idea and Signal (scoring identity, settlement terms), PublicSignal/PublicRecord, TargetPortfolio (generation, account, hedge groups, L2 clearance), execution and risk records with per-scope kills. Frozen collections throughout, DecisionRecord with provenance inside a UTC-normalized signed body, `core/fixed.py` (1e8, half-even or exact), `slickforge schemas export --check`.
