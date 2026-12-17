---
name: index_excerpts
description: Index and verify exact excerpts in Elasticsearch through MCP and repair moved paths.
---
1. Resolve the selection in catalog.json and inspect current sources. Skip empty documents.
2. Choose useful exact line ranges, counted from 1 inclusive. For tiny files use the full range if appropriate.
3. Call upsert_excerpts with document_id, start_line, end_line per range. The server derives text and metadata from source. Check every result.
4. Verify with search_excerpts and open the returned path to confirm the text. Quote IDs and lines.
5. After an indexed move check current_path. If pending_sync, call sync_document. A failed MCP operation is never a success.
