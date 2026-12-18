# Security Audit

## Critical findings

1. A privileged SSH password and host were embedded in `run_seed.py`. Current source now requires environment variables or a prompt, loads known hosts, and rejects unknown host keys. The exposed credential must be rotated immediately and Git history reviewed/purged through an approved incident-response process.
2. Real-looking staff spreadsheets, HR PDFs, and other institutional artifacts are tracked in Git. Repository access, clones, CI artifacts, and backups must be assessed. Do not merely add them to `.gitignore`.
3. Both employee import paths now create unique, undisclosed passwords. The Excel welcome notification and CSV export contain no password. New users set their password through the existing reset flow or contact HR if they lack a working email. Existing accounts require an approved credential remediation plan.

## Fixed in this change

- Discipline evidence upload now enforces record-level authorization.
- Uploads now use the shared 10 MB/extension validation.
- Discipline evidence deletion and upload are POST-only.
- Backup restore instructions no longer contain a literal database password.

## Additional risks

- `SECRET_KEY` has an insecure fallback.
- HTTP origins and secure-cookie defaults support plaintext deployment.
- Authorization is role-string based and duplicated across modules.
- Extension validation does not verify file signatures or malware.
- Direct media URLs may bypass application authorization depending on storage/web-server configuration; confidential files need protected delivery.
- Dependency versions require an online advisory scan.

Intrusive testing was not performed. No credentials were used or validated.
