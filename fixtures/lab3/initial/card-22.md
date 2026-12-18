# Reranking (IR-06)
Score a small candidate list with a cross encoder.
## Scenario
The reranking exercise compares a standard run and a deliberately interrupted run.
## Procedure
Score a small candidate list with a cross encoder. Keep both records and compare their identifiers.
## Policy
Policy IR-06 allows 26 minutes for the reranking exercise.
## Verification
Run 8 independent trials. Report any disagreement separately from a timeout.
## Limitation
CHECK-IR-06 — The second pass cannot recover excluded candidates.
