# Lease renewal (ST-07)
Refresh the lease while a worker owns a record.
## Scenario
The lease renewal exercise compares a standard run and a deliberately interrupted run.
## Procedure
Refresh the lease while a worker owns a record. Keep both records and compare their identifiers.
## Policy
Policy ST-07 allows 29 minutes for the lease renewal exercise.
## Verification
Run 9 independent trials. Report any disagreement separately from a timeout.
## Limitation
LIMIT-R07 — An expired lease can let two workers attempt the same update.
