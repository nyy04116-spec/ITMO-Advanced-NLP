# Retry policy (WF-01)
Retry transient operations after a bounded delay.
## Scenario
The retry policy exercise compares a standard run and a deliberately interrupted run.
## Procedure
Retry transient operations after a bounded delay. Keep both records and compare their identifiers.
## Policy
Policy WF-01 allows 11 minutes for the retry policy exercise.
## Verification
Run 3 independent trials. Report any disagreement separately from a timeout.
## Limitation
CHECK-WF-01 — A repeated write can duplicate an external effect.
