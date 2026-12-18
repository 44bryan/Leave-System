# Test results — 16 December 2026

Full discovery with `venv/test/Scripts/python.exe manage.py test --settings=leave_system.test_settings --noinput` passed 16 tests in 5.907 seconds. The test runner migrated and destroyed a separate SQLite database. The recruitment test now uses Django TestCase and synthetic users. The earlier seven-test run excluded that script because it wrote records on import.

Coverage includes employee history retention, random import passwords, reset recipient selection, disciplinary evidence access, mandatory leave reviews, cancellation ownership and method, balance calculations, holidays, aggregate reconciliation, notification isolation, recruitment scoring, independent appraisal totals and SQLite/media recovery helpers.

Django system checks passed. Migration dry run reported no changes. Deployment checks under test settings warned about HSTS, HTTPS redirect, the test signing key and both secure-cookie flags. Verify these against the actual proxy and environment before release.

Pending checks include concurrent PostgreSQL requests, complete role journeys, browser screenshots, external messaging, real backup destinations and historical reconciliation.
