# System Architecture Audit

Status: discovery baseline, 2026-12-16. This is not a production approval.

## Architecture

The repository is a Django 5.0.6 monolith served through WSGI/Gunicorn. Server-rendered Bootstrap templates share a common base layout. SQLite (`db.sqlite3`) is the local fallback; `DATABASE_URL` enables another database (documented as PostgreSQL). WhiteNoise serves static assets. Local media storage is the fallback and Cloudinary is optional. Authentication uses Django `User` with a one-to-one `accounts.Employee` profile and role strings.

Installed business apps: accounts, leaves, dashboard, discipline, contracts, notifications, appraisals, payroll, recognition, recruitment, medical_leave, offboarding, training, and backups.

Integrations discovered: SMTP/Resend, Cloudinary, Gemini, Twilio WhatsApp, S3/SSH backup destinations, PDF generation, Excel import/export. Scheduled work is implemented as management commands; no repository-owned scheduler definition was confirmed.

## Data and request flow

Browser -> Django URL/view -> role checks in view -> ORM model -> SQLite/PostgreSQL. Notifications are written through `notifications.utils`; file fields use local media or Cloudinary. Approval logic is distributed across module views rather than a central workflow engine.

## Baseline risks

- Role checks are duplicated across views and are not represented by a single policy layer.
- Workflow transitions and audit behavior are distributed, increasing inconsistent-state risk.
- Production-like database and confidential artifacts exist in the workspace; several HR documents are tracked by Git.
- README/project documentation is stale relative to the modules currently installed.
- No usable Python interpreter is installed, preventing runtime baselining.

## Inventory still required

Endpoint-by-endpoint behavior capture, staging screenshots, external scheduler configuration, production topology, log review, issue tracker review, and a verified dependency vulnerability scan remain pending.
