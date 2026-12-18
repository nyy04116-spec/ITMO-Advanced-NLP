# Idempotent publication (WF-08)
Use a stable run identifier as the output key.
## Scenario
The idempotent publication exercise compares a standard run and a deliberately interrupted run.
## Procedure
Use a stable run identifier as the output key. Keep both records and compare their identifiers.
## Policy
Policy WF-08 allows 32 minutes for the idempotent publication exercise.
## Verification
Run 10 independent trials. Report any disagreement separately from a timeout.
## Limitation
CHECK-WF-08 — Changing the key during a retry can create two reports.
