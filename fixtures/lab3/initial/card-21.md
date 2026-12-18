# Incremental backups (ST-06)
Persist changed blocks between periodic full copies.
## Scenario
The incremental backups exercise compares a standard run and a deliberately interrupted run.
## Procedure
Persist changed blocks between periodic full copies. Keep both records and compare their identifiers.
## Policy
Policy ST-06 allows 26 minutes for the incremental backups exercise.
## Verification
Run 8 independent trials. Report any disagreement separately from a timeout.
## Limitation
LIMIT-R06 — One corrupt delta can invalidate later recovery points.
