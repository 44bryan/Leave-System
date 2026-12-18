# Rollback Plan

The follow-up adds an attachment table and a nullable suspension resume date, plus two field-choice migrations. For application rollback, retain the additive schema. Reversing the discipline migration would drop the table and column, so do not reverse it after records have been written.

If staging validation fails, revert only the reviewed application commit and redeploy the previous artifact. Do not revert credential rotations. Verify discipline detail/upload/delete behavior and account export after rollback. Since no database transformation is included, database rollback should not be necessary; if any production data changes unexpectedly, stop traffic and follow the separately verified backup restore runbook with human approval.
