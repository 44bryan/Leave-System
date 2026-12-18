# HR Module Audit

Status: partial repository audit.

Discovered modules cover employee records/onboarding/documents, leave and medical leave, contracts, discipline, recruitment, appraisals, payroll documents, recognition, training, offboarding, notifications, dashboards, and backups.

Verified concerns:

- Employee bulk imports now generate separate undisclosed passwords. The existing password reset flow handles enrollment for staff with working email. Existing accounts require approved credential remediation.
- The employee management deletion route now preserves account and profile history and directs HR to the existing account lock control. Other administrative deletion paths remain in scope for review.
- Discipline evidence upload had object-level authorization gaps and no shared upload validation. Fixed in code; runtime test pending.
- Leave balances are derived from approved requests rather than an immutable transaction ledger. Cross-year requests are attributed by start year, which requires policy validation.
- Existing modules do not include a distinct general short-term permission model; no policy should be invented.

No historical HR records or balances were altered.
