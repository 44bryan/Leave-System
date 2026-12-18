# Audit Change Log

## 2026-12-16

### Follow-up

- Installed a local Python environment and isolated Django settings. Full discovery passed 16 tests.
- Added three missing migrations, protected employee history and removed shared passwords from new imports.
- Added leave row locking on supporting databases, review-stage checks, POST-only cancellation and nursing-stage overlap detection.
- Added read-only leave reconciliation and synthetic database and media recovery tests. Restore failures now propagate for missing components and failed validation.
- Converted the recruitment smoke script to an isolated Django test.

### Initial pass

- Added the required audit/improvement documentation set.
- Restricted discipline evidence upload to privileged case managers or the original proposal submitter.
- Made discipline evidence upload/deletion POST-only.
- Applied shared file size/extension validation to discipline evidence.
- Added discipline authorization/upload regression tests (not executed: Python unavailable).
- Removed a hard-coded SSH password and unsafe automatic host-key acceptance from current source.
- Replaced a literal database password in backup instructions with an environment variable.
- Removed the universal password column/value from employee account CSV export.
- Did not modify production-like data, balances, employee records, migrations, or UI design.
