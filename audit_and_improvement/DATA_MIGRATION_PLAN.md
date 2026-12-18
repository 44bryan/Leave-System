# Data Migration Plan

This change adds three migrations. Discipline adds a nullable suspension resume date and an attachment table. Dashboard and leave synchronize field choices without a data migration. All three applied to a fresh in-memory SQLite test database. Before applying them to an existing environment, compare the recorded migration state and physical schema on an isolated restore. If either discipline schema object already exists, reconcile the existing schema and data before proceeding. Do not blindly fake the migration.

For future constraints or ledgers: back up database and media; restore to isolated staging; generate read-only anomaly reports; add nullable/backward-compatible structures; backfill in logged batches with preview mode; reconcile totals; enforce constraints only after cleanup; rehearse rollback; obtain approval before production.

Historical leave balances, employee roles, passwords, and HR transactions must not be rewritten automatically.
