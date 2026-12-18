# Database integrity and reconciliation

The isolated migration run includes the discipline document table and nullable suspension resume date. Compare migration history and physical schema on a restored staging copy before deployment.

Run `python manage.py audit_leave_balances --year 2026` with staging settings and a read-only database account. The command reports aggregate availability, approved deductible days, missing balances, remaining days on existing balances, invalid date ranges, cross-year requests, pending counts and overlapping active requests. It counts affected requests, so both sides of a same-year overlap contribute. The synthetic test captured SELECT statements only.

The report follows existing start-year accounting. A negative balance may represent approved advance leave. HR must review exceptions before any adjustment. Historical totals remain unverified. Employee ID and employee/year uniqueness are enforced. Overlap prevention depends on application paths and database locking.
