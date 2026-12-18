# Business Logic Validation

## Confirmed implementation

- Leave working days exclude Saturday, Sunday, and configured public holidays.
- Leave balance usage sums approved deductible requests whose start date falls in the balance year.
- Medical leave, general leave, appraisals, contracts, and discipline implement separate workflows.

## Policy questions blocking validation

- Whether Saturday is a working day for any staff schedule.
- How cross-calendar-year leave is apportioned.
- Entitlement/proration, carryover expiry, advance leave, and cancellation policies.
- Which short-term permissions affect attendance or leave.
- Who may add evidence to formal disciplinary records beyond HR/director/CEO.

No institutional policy was inferred. Known-result calculation fixtures and concurrency tests remain required.
