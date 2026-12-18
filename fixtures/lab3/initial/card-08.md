# Worker recovery (WF-02)
Reopen unfinished work after the executor restarts.
## Scenario
The worker recovery exercise compares a standard run and a deliberately interrupted run.
## Procedure
Reopen unfinished work after the executor restarts. Keep both records and compare their identifiers.
## Policy
Policy WF-02 allows 14 minutes for the worker recovery exercise.
## Verification
Run 4 independent trials. Report any disagreement separately from a timeout.
## Limitation
CHECK-WF-02 — Recovered state may omit an uncommitted side effect.
