# Role and Permission Matrix

This matrix reflects code-level intent and requires runtime verification.

| Area | Employee | Manager/Unit Head | HR | Directors/CEO | Superuser |
|---|---|---|---|---|---|
| Own profile/documents | Own | Own | Broad employee access | Broad in selected views | Full |
| Leave | Submit/view own | Assigned approval queues | HR approval/reporting | Final/role-specific approval | Administrative |
| Discipline | Own formal notices | Own submitted proposals only | Full case handling | Role-specific/full | Full |
| Recruitment | Public application only | No management | Management | Code-dependent | Full |
| Appraisals | Own stage | Assigned stage | Initiate/validate | Review stages | Administrative |
| Payroll | Own payslips | Own | Manage | Code grants “HR or above” | Full |
| Backups/settings | None | None | Varies | Varies | Intended administrator |

Known gap fixed: managers/unit heads could upload documents to arbitrary discipline records. Full matrix testing must attempt direct URL and payload manipulation for every object type.
