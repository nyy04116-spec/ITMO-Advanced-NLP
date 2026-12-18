# Relational checkpoints (ST-05)
Commit the state and its progress cursor in one database transaction.
## Scenario
The relational checkpoints exercise compares a standard run and a deliberately interrupted run.
## Procedure
Commit the state and its progress cursor in one database transaction. Keep both records and compare their identifiers.
## Policy
Policy ST-05 allows 23 minutes for the relational checkpoints exercise.
## Verification
Run 7 independent trials. Report any disagreement separately from a timeout.
## Limitation
LIMIT-R05 — Long transactions can delay concurrent writers.
