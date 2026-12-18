# Replica lag (ST-03)
Read a recent commit from the writer before trusting a replica.
## Scenario
The replica lag exercise compares a standard run and a deliberately interrupted run.
## Procedure
Read a recent commit from the writer before trusting a replica. Keep both records and compare their identifiers.
## Policy
Policy ST-03 allows 17 minutes for the replica lag exercise.
## Verification
Run 5 independent trials. Report any disagreement separately from a timeout.
## Limitation
LIMIT-R03 — A delayed replica can expose stale state.
