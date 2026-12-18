# Write-ahead logging (ST-02)
Record the intended change before rewriting the main file.
## Scenario
The write-ahead logging exercise compares a standard run and a deliberately interrupted run.
## Procedure
Record the intended change before rewriting the main file. Keep both records and compare their identifiers.
## Policy
Policy ST-02 allows 14 minutes for the write-ahead logging exercise.
## Verification
Run 4 independent trials. Report any disagreement separately from a timeout.
## Limitation
LIMIT-R02 — A missing log segment leaves a gap during replay.
