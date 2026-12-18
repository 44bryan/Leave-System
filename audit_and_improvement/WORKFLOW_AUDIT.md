# Workflow Audit

Approval logic is fragmented across module views. Leave includes optional unit-head and nurse-superintendent stages, manager, HR, director, delegation/acting roles, consultation, cancellation, and reversal. Appraisals and medical leave use separate state machines.

Risks:

- State transitions are not centrally declared.
- Concurrent approval protection was not confirmed.
- Several mutations use view-local authorization and transaction handling.
- Inactive/missing approver handling requires scenario testing.
- Audit coverage is inconsistent.

Recommended next step: document each module's allowed state-transition table, then add atomic compare-and-update behavior and transition audit records without changing visible journeys.
