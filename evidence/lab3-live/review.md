# Lab 3 · Source audit

This independent local rendering uses the saved trace and source files. The [session](session.json) retains the original Qwen texts, including the off-topic replies in turns 4 and 5.

## Direct questions and comparison

- Turn 1 [E6] · Policy ST-01 allows 11 minutes for the snapshot retention exercise. (`1ee4883c-6bb0-4a29-900f-d0f330991c54:0004`, lines 7–8)
- Turn 2 [E7] · Run 3 independent trials. Report any disagreement separately from a timeout. (`1ee4883c-6bb0-4a29-900f-d0f330991c54:0005`, lines 9–10)
- Turn 3 [E6] · Policy ST-01 allows 11 minutes for the snapshot retention exercise. (`1ee4883c-6bb0-4a29-900f-d0f330991c54:0004`, lines 7–8)
- Turn 3 [E14] · Policy ST-08 allows 32 minutes for the restore drills exercise. (`f6a18719-7664-42e4-b84a-7f2f4993392e:0004`, lines 7–8)

The restore drill allows 21 more minutes than the snapshot exercise.

## Storage scan

The first pass covered 7 of 48 parts and found LIMIT-R01. The resumed pass read the remaining 41 parts. The checked set matches all storage fragment IDs. Both L2 searches reached offsets 0, 2, 4 and 6.

The main model repeated an earlier time-limit answer in the last two turns. The list below comes from the exhaustive child's validated records.

COMPLETE | job-1ead75c2969a | 48/48 parts checked
8 complete documents, 0 parts remaining.
- LIMIT-R01 — Expired snapshots cannot restore older edits. [1ee4883c-6bb0-4a29-900f-d0f330991c54 / 1ee4883c-6bb0-4a29-900f-d0f330991c54:0006 L12-12]
- LIMIT-R02 — A missing log segment leaves a gap during replay. [9903f64f-9dac-4dd4-af4a-1ab683a9f0c1 / 9903f64f-9dac-4dd4-af4a-1ab683a9f0c1:0006 L12-12]
- LIMIT-R03 — A delayed replica can expose stale state. [b14ee034-d07f-479d-9274-aa17db24dcc7 / b14ee034-d07f-479d-9274-aa17db24dcc7:0006 L12-12]
- LIMIT-R04 — Deleting a shared object breaks its remaining references. [ac232a6b-7873-4972-acc0-58ee4e571348 / ac232a6b-7873-4972-acc0-58ee4e571348:0006 L12-12]
- LIMIT-R05 — Long transactions can delay concurrent writers. [d0d7cd62-d729-46d9-babf-0741147ff536 / d0d7cd62-d729-46d9-babf-0741147ff536:0006 L12-12]
- LIMIT-R06 — One corrupt delta can invalidate later recovery points. [efd1cf44-2d99-4b0b-a4b5-c84e219fcdd2 / efd1cf44-2d99-4b0b-a4b5-c84e219fcdd2:0006 L12-12]
- LIMIT-R07 — An expired lease can let two workers attempt the same update. [1129442b-c617-48a8-ad1c-595e04e12fff / 1129442b-c617-48a8-ad1c-595e04e12fff:0006 L12-12]
- LIMIT-R08 — An unchecked archive may conceal a damaged snapshot. [f6a18719-7664-42e4-b84a-7f2f4993392e / f6a18719-7664-42e4-b84a-7f2f4993392e:0006 L12-12]

[Partial coverage](partial.json) · [Complete coverage](complete.json) · [Raw trace](trace.jsonl)
