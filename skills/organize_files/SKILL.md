---
name: organize_files
description: Inspect and organize local documents, resolve conflicts and maintain the catalog.
---
1. List input and its subfolders afresh. For follow-up moves check data and catalog.json.
2. Read each new file. Choose categories from content or user preferences. Explain ambiguous choices or ask. Place empty files in data/review.
3. Call move for each file. For a collision propose a different destination or ask before retrying. Never recreate a file via write.
4. Confirm the returned document ID and path. Move manages catalog.json and index synchronization. Report pending sync and retry with sync_document if needed.
5. Summarize source-to-destination changes. Do not index new files unless requested.
