# Restore drills
Recovery drills test whether saved application state can be restored.

## Restore procedure
Restore the newest verified snapshot in a separate process and compare the recorded digest.
## Failure handling
When validation fails, retry with the preceding verified snapshot.
