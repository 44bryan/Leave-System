# Production Deployment Plan

Deployment is not approved.

Prerequisites: rotate exposed SSH/database/default credentials; establish Python environment; run full checks/tests; run dependency scan; review diffs; back up and restore-test staging; validate role matrix and critical workflows; capture UI baselines; approve remaining policy questions.

Deploy only through staging, then a reviewed change window. Apply no destructive migration. Confirm environment-only secrets, HTTPS, secure cookies, HSTS, allowed hosts/origins, media access controls, monitoring, and rollback artifacts. Smoke-test authentication, leave approvals, discipline access, employee documents, notifications, reports, and backups before release acceptance.
