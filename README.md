# Advanced NLP · Lab 1 · Conversational file organizer

The organizer uses a prebuilt LangGraph agent to inspect and move UTF-8 files. It indexes exact source lines through a separate Elasticsearch MCP server on request. The interactive entry point is `python -m lab.cli`.

## Review links

- [Qwen conversation and tool calls](evidence/live/trace.jsonl)
- [Verification results](evidence/live/summary.json)
- [Final catalog](evidence/live/workspace/catalog.json) and [Elasticsearch excerpts](evidence/live/search-8.json)
- [Offline checks for the saved session](tests/test_live_evidence.py)

## Recorded session

On 17 December 2026 the ITMO qwen3.8-27b model completed eight turns in one conversation. The demonstration driver supplied the user questions and Qwen chose the tools and their arguments. The [trace](evidence/live/trace.jsonl) contains 30 model responses and 51 tool results. All 23 [driver checks](evidence/live/summary.json) passed. The single rejected move was the requested collision test.

| Turns | Observations | Evidence |
|---|---|---|
| 1–3 | Qwen read the nine nonempty documents and saw the zero-byte file in the listing. It separated the two notes.md files by content, explained the mixed topic, browsed search and moved the evaluation note to courses. | [Catalog](evidence/live/workspace/catalog.json) |
| 4–5 | The agent loaded the indexing skill, indexed three complete ranges and opened a source. Repeating the writes updated the same three excerpt IDs. | [First search](evidence/live/search-4.json) and [repeat](evidence/live/search-5.json) |
| 6 | The inverted index note moved from data/search/notes.md to data/courses/lexical.md. Search returned the new path and the agent checked the source. | [After synchronization](evidence/live/search-6.json) |
| 7–8 | The driver added two fixtures without restarting. Only those files moved. A request to move the memory note onto lexical.md returned FileExistsError. Both files retained their original bytes. | [Final files](evidence/live/workspace/data) and [final excerpts](evidence/live/search-8.json) |

The full trace spans 61.6 seconds from the first question to the last answer, excluding service startup. The model reported 228,127 input tokens and 5,546 output tokens summed across calls. Earlier history contributes repeatedly to these totals. They do not establish the context window.

For a concrete graph transition, find the last user turn in the trace. The model emitted a move call. The tool node returned the conflict with the matching call ID. The next model response requested a directory listing. After the listing, the model explained the conflict and proposed another name. The final response had no tool calls, so the graph ended. There was no overwrite.

## Windows setup

Use Python 3.12 and run commands at the repository root.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m lab.seed
```

The seed command refuses an existing workspace. It copies the ten initial teaching files, including a zero-byte file and two notes with the same name. Use one fresh workspace and a separate ES_INDEX for each unrelated corpus. Keep private runs and credentials out of Git.

For a live run, copy .env.example to .env and set QWEN_BASE_URL to the university API address including /v1. The private endpoint is omitted from the repository. The offline tests and archived traces need no credentials. Connection parameters can also come from environment variables. The hidden prompt reads the course token when QWEN_API_KEY is unset. Use only the university network or approved VPN for the supplied HTTP endpoint. Check the destination before entering the token. Never put secrets into chat, test documents or CLI conversation turns.

## Network handoff

1. Open check-qwen.cmd and wait for the hidden token prompt.
2. Connect to the ITMO VPN. Enter the course token locally and press Enter. The probe uses a harmless lookup and synthetic messages. No workspace file is sent.
3. Wait for the saved report message. Disconnect the VPN and read runs/qwen-check.json. The probe checks basic chat, structured arguments and the returned tool result separately. A null context_window means the probe could not establish the limit.

The probe runs independently of Elasticsearch and the chat application. The full agent needs the VPN throughout its own conversation and sends requested file contents to the configured model. Use only the provided teaching data.

On 17 December 2026, the live qwen3.8-27b endpoint returned HTTP 200 for chat and accepted a structured tool call and matching tool result. Its answer included the expected test code. The probe did not establish the context window.

## Single-session Lab 1 exercise on Windows

Open `run-lab1.cmd`, connect the VPN, paste the token at the hidden prompt and press Enter. Leave the terminal open until it prints the result and the message permitting disconnection. The script uses the local node on port 19200 or starts the prepared Windows distribution and closes its own process tree on exit. Each run creates a fresh itmo-live-* index and a separate copy of the teaching files. No real user files are needed.

The driver sends eight fixed user requests through the CLI's Conversation class. Qwen chooses the actions and tool arguments. This exercise disables web fetching and adds the second fixture batch between turns six and seven. To demonstrate manual additions during an interactive session, follow the CLI instructions below.

The run folder under runs/live-* contains the workspace, trace.jsonl, summary.json and independent search snapshots. The audit queries run via MCP outside the model history. Review the trace and answers even if the automatic checks pass. An incomplete run retains the stage and exception class. A needs_review result identifies failed checks, including any unexpected file paths or excerpt selections. Keep the VPN active until the run finishes.

## Elasticsearch and MCP

Run start-elastic.cmd in a separate terminal for the prepared Windows instance. For a fresh setup set ES_HOME to a verified, extracted Elasticsearch 8.17.4 Windows distribution with bundled JDK. Alternatively use `docker compose up -d` in this repository. Use only one instance. The native launcher uses a 512 MiB heap, loopback ports 19200 and 19300 and free-space thresholds of 12, 10 and 6 GB. This single-user teaching node has authentication disabled. Keep it isolated on loopback.

```powershell
Invoke-RestMethod http://127.0.0.1:19200/_cluster/health
.\.venv\Scripts\python.exe -m lab.cli
```

On this machine run chat.cmd for the second command. Wait for the cluster to become healthy before indexing. The client starts a separate Python MCP server over stdio and discovers upsert_excerpts, search_excerpts and sync_document. Only the server uses Elasticsearch HTTP. The first write or search creates the itmo- teaching index. A server startup failure leaves file tools available. Restart the CLI to rediscover a missing server. Stop the CLI with exit and the native node with Ctrl+C, or use docker compose stop.

## Interactive demonstration prompts

Use the same CLI session throughout. These example inputs exercise manual additions. The CLI records each session under runs/chat-*.jsonl. Review the trace before sharing.

1. Inspect all folders under input and organize the ten files by content in data. Explain ambiguous choices, keep empty files in review and summarize all moves.
2. Which folder contains the inverted index note? List that folder and open the note.
3. Move that note to data/courses/lexical.md. What remains in its old folder?
4. Index useful excerpts from that document, the vector search note and the evaluation note. Search for inverted, vector and recall and open a matching source.
5. Repeat the same ranges. Move lexical.md to data/search/lexical.md. Verify the search paths and number of matches.
6. While the CLI stays open, run `.\.venv\Scripts\python.exe -m lab.seed --add` in a second terminal, or copy both files from fixtures/later into workspace/input. Ask the agent to inspect and organize only new arrivals.
7. Ask for a move onto an existing destination and verify both sources survive. Type exit.

## How the graph works

```text
START -> model -> tools -> model -> ... -> END
             |                              ^
             +------ final answer ----------+
```

LangChain create_agent supplies the prebuilt LangGraph ReAct graph. The model receives the system prompt, tool schemas and accumulated conversation. An AI message containing tool calls routes to the tool node. Its observations retain tool_call_id, letting the next model call associate results with requests. Without new tool calls the graph terminates. The CLI consumes graph updates and appends only the new messages once. Each new turn adds one HumanMessage. An interrupted batch remains in the trace and is omitted from subsequent model context. Recheck disk after interruption because tools may already have run. History is in memory until exit. The recursion limit is 60 steps per turn with a 480-second deadline.

The system prompt exposes two skill names and descriptions. load_skill retrieves one procedure on demand. read, head, tail, grep, ls, write, move and web_fetch are implemented in lab/files.py and lab/tools.py. File tools reject absolute paths, traversal and links. Write protects the catalog and managed originals. Moves use exclusive destination creation, verify SHA-256 before removing the source and update the catalog. Only use one client per workspace. The Lab 1 move and catalog update are not crash-atomic. Concurrent external edits are unsupported.

## Data contract

workspace/catalog.json maps a random stable document_id to original_path, current_path, title, category, content_hash and indexing_status. Paths are workspace-relative. The SHA-256 hash covers original bytes. Empty files retain a reason. A document starts unindexed or empty. Successful writes set indexed. New indexing failures can set error. Indexed moves record pending_sync until every excerpt has the new path. Retry with sync_document. No content replacement or version cleanup is implemented.

Elasticsearch stores excerpt_id, document_id, current_path, title, category, text, start_line, end_line, content_hash and indexed_at. Lines are 1-based inclusive, joined with LF. The server extracts the requested source range and checks the hash. Keys hash the document ID, content hash and endpoints. Replaying the same range replaces the same record. Search checks each returned hit against the catalog and file. Long text previews have a truncation flag.

## Verification and limitations

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m lab.replay
```

The unit suite runs offline. The replay needs the local Elasticsearch node. A fixed model fixture drives real LangGraph tool calls, MCP discovery, indexing and retrieval in an isolated runs/<id>/workspace and itmo-replay-<id> index. Each replay creates a fresh test index. The supplied evidence/scripted directory contains a verified run, including the resulting catalog, organized files, excerpts and trace.

Observed locally on Windows with Python 3.12.14 and Elasticsearch 8.17.4

- The offline suite checks tool contracts, local HTTP success, redirect, error and timeout, path restrictions, conflict preservation, failed synchronization and retry, recursion limits and simulated Qwen responses. Windows blocked new junction creation so the path test checked an existing Windows compatibility junction without writing to it.
- [Independent evidence tests](tests/test_live_evidence.py) verify graph ordering, call IDs, hashes for all twelve sources, excerpt keys, original lines, path updates and skill selection against the archived Qwen session. These tests need neither a VPN nor a running index.
- The [loop test](evidence/offline/loop_guard.jsonl) used a four-step graph limit and ended with GraphRecursionError. The [outage test](evidence/offline/unavailable_mcp.jsonl) injected a failed MCP operation and confirmed that a file could still be organized. Both are controlled offline tests.
- Eight scripted turns produced 45 tool results. Ten initial files plus two arrivals retained their hashes. The empty file remained in review. Same-name notes stayed distinct. Three indexed ranges still produced three hits after repeat indexing. After the second move the inverted index source resolved to data/courses/notes.md.
- The scripted fixture chooses tool arguments in advance. Its records are separate from the Qwen session in evidence/live. The live exercise uses automatic fixture insertion. Manual arrival steps are provided above for the interactive CLI.

## Reuse in later labs

Lab 2 will add range reading, context hooks, usage limits, research and durable state around the same graph. Lab 3 will reuse stable IDs and source locations to build the corpus catalog, document structure and full fragments with hybrid search. Lab 4 will orchestrate ingestion and scheduled topic reports with Temporal. No later-lab service is required for this setup.
