# Bug and Issue Register

| ID | Priority | Finding | Location | State | Regression evidence |
|---|---|---|---|---|---|
| SEC-001 | P0 | Privileged SSH password committed in source | `run_seed.py` | Secret removed from current source; rotation/history purge required | Static diff only |
| SEC-002 | P0 | Universal employee default password exposed by import workflow/UI/export | `accounts/views.py`, account templates | New imports use unique random passwords and existing reset flow; old accounts require approved remediation | Password generation test added |
| SEC-003 | P0 | Confidential staff spreadsheets and named HR documents tracked by Git | repository root/history | Awaiting approved incident response/history cleanup | `git ls-files` confirmed |
| DISC-001 | P1 | Unrelated manager could attach evidence to another disciplinary case by ID | `discipline/views.py` | Fixed in code | Tests added; not run |
| DISC-002 | P1 | Discipline document deletion accepted GET | `discipline/views.py` | Fixed in code | Test added; not run |
| DISC-003 | P1 | Discipline evidence uploads bypassed shared type/size checks | `discipline/views.py` | Fixed in code | Test added; not run |
| EMP-001 | P1 | Permanent employee deletion can cascade into historical data | `accounts/views.py` | Employee-facing management route now preserves records; admin and maintenance paths require separate review | Record retention test added |
| LEAVE-001 | P1 | Cross-year deductible leave is charged wholly to start year | `leaves/models.py` | Awaiting institutional policy | Not run |
| OPS-001 | P1 | No executable Python runtime available for checks/tests | development environment | Workspace-local Python 3.12 installed | Changed modules compile |
| SEC-004 | P1 | Insecure Django fallback secret permits production startup without configured secret | `leave_system/settings.py` | Deferred to avoid unverified outage; must fail closed after staging validation | Not run |
| PERF-001 | P2 | Leave balance properties execute repeated aggregate queries | `leaves/models.py` and dashboard consumers | Deferred pending measured baseline | Not measured |
| DOC-001 | P2 | README and project docs expose demo credentials and stale workflow | root documentation | Deferred; credential validity must be checked and rotated first | Static inspection |

States mean exactly what they say; “fixed in code” is not equivalent to tested or deployable.
