# Persistent state

SQLite uses WAL and foreign keys. Each successful command writes one runtime event inside the same transaction as its domain changes. The audit process appends a deterministic digest to its ordered event chain without storing request bodies.

Each database file keeps one long-lived anchor connection open. WAL runs a checkpoint when the last connection closes, so the anchor lets the repeated read path avoid that cost; the anchor never joins a transaction. WAL uses `synchronous=NORMAL`, which keeps commits atomic and durable across process crashes.

An issued placement stores its exact comparison basis and a SHA-256 digest in `placements_revisions`. Reads recompute the current comparison from events and verify the stored digest before returning it.

The storage process creates a consistent SQLite backup and checks its integrity before atomically replacing `latest.snapshot`. Copy it outside the active volume before removing the volume. Restore to a separate database while the service is stopped, open the copy and run `PRAGMA integrity_check` before switching the configured path.

Schema initialization applies the root domain schema once. Ordered migration files are named by their intended application order and are applied under a write lock.
