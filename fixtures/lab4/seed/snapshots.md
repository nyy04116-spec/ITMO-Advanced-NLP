# Snapshot retention
A snapshot stores the last confirmed application state for recovery.

## Retention
Keep the last three verified snapshots and record their digests before deleting older copies.
## Validation
Recovery exercises must include a snapshot created before an interrupted write.
