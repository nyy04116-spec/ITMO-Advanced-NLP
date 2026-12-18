# Advanced NLP · Agent systems

This repository contains the four ITMO Advanced NLP labs. Each lab builds on the preceding implementation. The links below open the recorded experiments without requiring a university connection.

| Lab | Implementation and instructions | Evidence from the course model |
|---|---|---|
| 1 | [Conversational file organizer](#lab-1--conversational-file-organizer) | [Session summary](evidence/live/summary.json) · [Trace](evidence/live/trace.jsonl) |
| 2 | [Durable research harness](#lab-2--durable-research-harness) | [Counters](evidence/lab2-live/comparison.json) · [Local research](evidence/lab2-live/local/report.md) · [Web research](evidence/lab2-live/web/report.md) |
| 3 | [Hybrid navigational search](#lab-3--hybrid-navigational-search) | [Source audit](evidence/lab3-live/review.md) · [Trace](evidence/lab3-live/trace.jsonl) |
| 4 | [Automatic ingestion and scheduled topic reports](#lab-4--automatic-ingestion-and-scheduled-topic-reports) | [Report history](evidence/lab4-live/L0.json) · [Temporal events](evidence/lab4-live/history.jsonl) · [Activity trace](evidence/lab4-live/automation.jsonl) |

**Reading the evidence.** Lab 2 used a local renderer after the final generation requests reached their limits. Lab 3 retains two off-topic model replies alongside the verified scan results. The corresponding sections document these limitations. The Lab 4 reports use Qwen topic decisions and a deterministic Markdown publisher.

## Lab 4 · Automatic ingestion and scheduled topic reports

A detector starts [FileArrival](automation/flows.py) after a completed file appears. A real Temporal Schedule starts [TopicPeriod](automation/flows.py). A single Worker per corpus serializes local catalog writes. The two workflows pass IDs and short metadata to [Activities](automation/activities.py). Only the Activities call the model, open MCP sessions and modify the corpus.

### Demonstration evidence

The live run used **qwen3.8-27b** with a local Temporal Service, Python Worker, Schedule, MCP server, sentence encoder and Elasticsearch. Four file workflows, two scheduled analyses and one deliberate limit test completed. Across those seven tasks the harness recorded 17 model calls, 16,008 charged tokens and 57 charged tool operations. The [offline rehearsal](evidence/lab4-fixture/checks.json) uses a scripted model and is archived separately.

| Check | Evidence |
|---|---|
| Detector restart, new files, duplicate event and Worker recovery | [Activity attempts and task IDs](evidence/lab4-live/automation.jsonl) · [Temporal history projection](evidence/lab4-live/history.jsonl) |
| Limit and retry after writing the report | [Partial report covering 1 of 3 sources](evidence/lab4-live/data/_reports/topics-42a2c756af3c824514.md) |
| First scheduled run | [3 sources and 2 topics](evidence/lab4-live/data/_reports/topics-40989b9c4ef8d7586b.md) |
| Next scheduled run after corpus growth | [4 sources and 3 topics](evidence/lab4-live/data/_reports/topics-ba74e82d6b9b93e358.md) |
| Open by report ID or latest pointer | [L0](evidence/lab4-live/L0.json) · [L1 and section pointers](evidence/lab4-live/navigation.json) · [Per-task counters and findings](evidence/lab4-live/checks.json) |

The first scheduled analysis resumed with two documents already reviewed and 806 tokens already charged. The ingestion retry retained its 3,073-token charge. The injected publication failure occurred after the partial report had been written. Both attempts returned the same report ID and hash. The next scheduled report added solar microgrid storage, with the earlier reports excluded from its input.

### Setup and one-command run

Use Python 3.12 in an activated virtual environment at the repository root. Install the pinned packages with `python -m pip install -r requirements.txt`. Run `python -m navigation.embedding` with Internet access to prepare the checked encoder. For Windows, set ES_HOME to Elasticsearch 8.17.4 and put temporal.exe on PATH or set TEMPORAL_CLI to its full path. The prepared workstation has local copies. The demonstration uses [Temporal CLI v1.11.0](https://github.com/temporalio/cli/releases/tag/v1.11.0) with Server 1.33.0 and temporalio 1.38.0. The verified Windows amd64 ZIP SHA-256 is `73d53064380794bf3e411bc5e378be64988314114c0c09bcf4bdd637bf57e8cb`.

- Rehearse offline with `python -m automation.demo --fixture --interval 12`. Use a fresh experiment name for each independent demonstration. The default generates one.
- To run the live experiment, configure QWEN_BASE_URL as in Lab 3, connect to the university network and run [run-lab4.cmd](run-lab4.cmd). The Windows launcher also accepts the previously prepared endpoint file. Enter the key only at the hidden prompt. The command `python -m automation.demo --interval 20` runs the same live experiment from an activated environment.
- The controller starts a persistent loopback Temporal development service and a local ES node, adds files, tests the detector, stops and replaces two dedicated Worker processes during active Activities, and checks two scheduled reports. Leave the window open through both restarts. The demo uses a separate, intentionally limited workflow to test a retry after a successful write. Only this test Worker enables failure injection.
- The demo automatically exports a validated allowlist to evidence/lab4-live or evidence/lab4-fixture. A later independent run gets a suffix to preserve the earlier archive. Keep .lab2, .temporal, .env, model weights and process logs private. Recheck exported text before publishing. Run `python -m pytest -q` for network-free tests of the saved evidence and earlier labs.

### Run the components separately

These commands use a different corpus called `example`. Start the services and long-running components in separate terminals. Use the same project folder and environment in each. These local development services have no authentication and must stay on loopback.

```powershell
# Terminal 1
New-Item -ItemType Directory -Force .temporal
temporal server start-dev --ip 127.0.0.1 --port 17233 --headless --db-filename .temporal/manual.db
# Terminal 2
.\start-elastic.cmd
# Terminal 3
python -m automation.cli init example
python -m automation.cli worker example
# Terminal 4
python -m automation.cli detect example
```

In a fifth terminal use the following commands. For a model-free trial add `--fixture` to the Worker command. The normal Schedule is unlimited. The demo limits its Schedule to two actions and pauses it during the controlled growth step, then resumes it for the next timed action. There is no application timer launching reports.

```powershell
$inbox = ".lab2/nav-auto-example/workspace/input"
Copy-Item fixtures/lab4/seed/*.md $inbox
Copy-Item fixtures/lab4/arrivals/*.md $inbox
python -m automation.cli status example
python -m automation.cli schedule example --interval 60
# Once the first scheduled report is available
python -m automation.cli open example
Copy-Item fixtures/lab4/growth/solar.md $inbox
temporal schedule describe --address 127.0.0.1:17233 --schedule-id itmo-l4-example-topics
python -m automation.cli status example
python -m automation.cli open example --report latest
python -m automation.cli pause example
python -m automation.cli resume example
python -m automation.cli stop example
```

To replay indexing from scratch, repeat init, Worker and detector with a fresh name and copy the same fixtures into its input folder. Search confirmation runs inside each ingestion Activity. Stop the foreground components with Ctrl+C. Restarting the Worker with the same name reopens its harness tasks. Use `open example --report REPORT_ID` with an ID from L0 to retrieve an older report.

### Boundaries and recovery

- The [detector](automation/control.py) scans the top level of workspace/input at startup and at regular intervals. It accepts nonempty UTF-8 .md and .txt files up to 1 MiB. File size and modification time must be stable across two polls and a digest check. Prefer writing to a .part file followed by a same-directory rename for slow transfers. Replacement and deletion are outside the assignment.
- The normalized relative path and SHA-256 determine the file key and Workflow ID. Temporal rejects repeated starts while running or after success. A retry reopens the same Lab 2 task. The [Lab 3 organizer](navigation/ingest.py) inspects a staged copy, chooses its category and summary, moves it through Lab 1 and upserts deterministic L1/L2 keys via MCP. The incoming original becomes a private receipt after source, index counts and both search levels have been verified.
- Each period freezes L0 source IDs eligible at Workflow start. Reports have a separate registry and never enter the source list. The [topic agent](automation/topics.py) receives up to two L1 records, L2 source evidence and earlier topic labels per packet. It assigns and merges labels. The harness saves completed packets, counters, graph checkpoints and raw artifacts on disk. A retry reuses that ledger. Reports cover all documents in scope, with selected L2 support per document rather than exhaustive text analysis.
- [Publication](automation/store.py) derives one stable ID from the period Workflow ID. It atomically replaces the Markdown file and L0 metadata in separate steps, verifies identical retries and retains the latest pointer by start time. Missing findings force a partial label and an explicit omission list. Concurrent schedule actions use SKIP. Each Activity allows three attempts, an initial two-second retry delay, a 15-second heartbeat timeout, nine minutes per attempt and 30 minutes overall. Use one local Worker per corpus and keep its files and ES volume together.
- The public history export contains service event IDs, times, attempt numbers, retry limits and payload byte counts. The companion automation trace links them to harness task IDs and source paths. This is a single-machine demonstration. It does not provide distributed filesystem coordination.

## Lab 3 · Hybrid navigational search

The university model **qwen3.8-27b** completed five functional checks. The [source audit](evidence/lab3-live/review.md) links the comparison and eight storage limitations to individual fragments. The first three answers identify the 11-minute allowance, three verification trials and the 21-minute difference between ST-01 and ST-08.

| Functional check | Saved result |
|---|---|
| Initial load and two later files | [43 documents and 203 parts](evidence/lab3-live/initial.json) → [45 documents and 215 parts](evidence/lab3-live/L0.json). Repeating the later import leaves the manifest unchanged. |
| Hierarchy | [Catalog](evidence/lab3-live/catalog.json) · [L1 structures](evidence/lab3-live/L1.json) · [L2 sources](evidence/lab3-live/L2.jsonl) |
| Six method and level pairs | [Queries, matching records and linked sources](evidence/lab3-live/controls.json) |
| Direct, follow-up and delegated turns | [Questions, responses, jobs and counters](evidence/lab3-live/session.json) · [Ordered events](evidence/lab3-live/trace.jsonl) |
| Exhaustive traversal | [7 of 48 parts and the remaining ranges](evidence/lab3-live/partial.json) → [48 of 48 across eight documents](evidence/lab3-live/complete.json) |

**Recorded limitation.** In the last two turns the main model repeated its first time-limit answer after compaction. The returned child evidence and progress counters remained correct. The main agent also attempted to resume prematurely on the partial turn. The harness rejected that call and the next process resumed at the stored cursor. The original model responses remain in the trace. The audit renders the exhaustive results locally from the saved child records and checks the text against every original file. Run `python -m navigation.review` to reproduce it for this archive.

The current code preserves the question associated with the retained action during compaction and displays the exhaustive ledger directly. Those changes were checked offline with the [scripted model](evidence/lab3-fixture/session.json) and real Elasticsearch after the Qwen run. The fixture is separate from all live records.

| Technical counter | Qwen, cumulative | Offline fixture |
|---|---:|---:|
| Model calls | 113 | 44 |
| Charged tool operations | 440 | 235 |
| Charged tokens | 254,829 | 290,769 |
| Peak context reservation | 11,852 | 9,866 |
| Compactions | 37 | 0 |
| Restarts | 7 | 5 |

The live totals include the initial tool loop, a deliberate import pause and an empty length-limited response during batch two. Both failed attempts remain visible. Resumption preserved the four previously indexed cards, IDs and spending. The model reported 234,091 tokens and the harness charged 20,738 for local compaction. Fixture charges use conservative reservations. Tool counts include nested file and MCP operations. All eight storage documents were checked with zero traversal errors and no remaining ranges. The application checks measure execution and source coverage only.

### Reproduce

Use Python 3.12 from the project root. Install the pinned packages and download the two checksum-verified model files before connecting to the university network.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m navigation.embedding
```

For the Windows launcher set ES_HOME to the extracted Elasticsearch 8.17.4 distribution or use an already running local node on port 19200. The prepared workstation has a shared runtime and cached weights. The native launcher binds to loopback and starts a single-user node with authentication disabled. Keep it isolated. For Docker, use `docker compose up -d` and the CLI below.

* Run `python -m navigation.demo --fixture` in the activated environment for the offline rehearsal. Use `--name NAME` to create a new isolated run.
* For the course model, set QWEN_BASE_URL to the school endpoint including /v1 in the environment or local .env. The prepared Windows launcher can also read the local endpoint file. Connect to the university network and run [run-lab3.cmd](run-lab3.cmd). The default model is qwen3.8-27b. Only enter the token at the hidden prompt. The script automatically starts fresh Python processes after the first import batch and after seven exhaustive parts. It records private state under .lab2/nav-course.
* Run `python -m pytest -q` to test the implementation and verify the archived fixture. After inspecting a completed teaching run, `python -m navigation.archive course` exports its demonstration to evidence/lab3-live. Review the text before sharing. Keep .env, .lab2, databases, logs and downloaded models private.

### Separate organizer CLI and conversation

Start Elasticsearch first with `start-elastic.cmd` in a separate terminal or Docker. Use a new corpus name for a manual run. These commands use the activated Python environment. The second command is the **separate new-folder invocation of the extended Lab 1 agent**.

```powershell
python -m navigation.cli ingest example fixtures/lab3/initial
python -m navigation.cli ingest example fixtures/lab3/later
python -m navigation.cli ingest example fixtures/lab3/later
python -m navigation.cli ask example "How much time does ST-01 allow?"
python -m navigation.cli chat example
```

Try “How many trials does its verification section require?” and type /exit to leave. The same corpus name reopens its history. Use a separate name for each provider. The offline fixture implements only the demonstration dialogue.

The organizer accepts a dedicated relative folder of UTF-8 .md and .txt files up to 1 MiB each below the repository root. It stages verified copies inside the task workspace. The key combines the relative input path and content digest. A retry skips committed entries and reuses decisions, IDs and Elasticsearch keys. Updating, moving or deleting a previously indexed source outside this workflow is out of scope. The Lab 1 empty file stays visible in the file catalog with no searchable text.

### Data and tools

* [Ingestion](navigation/ingest.py) reuses the [Lab 1 agent factory](lab/cli.py), [system prompt](lab/system.txt), [skills](skills), file operations and stdio bridge. It reads content, chooses categories and writes short summaries in batches of up to four. The ST series shares an author-defined storage folder. Other topics are chosen from content. Bounded input ranges, tool previews and content-addressed artifacts protect the prompt. The archived Lab 1 originals retain their IDs. The original teaching cards use synthetic policies, independent of the university's rules.
* [L0](navigation/model.py) stores the title, path, SHA-256, category, document ID, L1 pointer and part count. The manifest is frozen after each import. L1 stores the description, summary and table of contents. L2 records every source line in document order. Section headers, length and line count determine boundaries. Each fragment ID joins the document UUID and a 1-based position. The source reader verifies the hash and exposes inclusive lines, section and neighbor links.
* [MCP server](navigation/server.py) uses a per-corpus Elasticsearch index with level filters, keyword IDs, analyzed text and 384-dimensional dense vectors. The CPU [encoder](navigation/embedding.py) pins Xenova/all-MiniLM-L6-v2 at 751bff37182d3f1213fa05d7196b954e230abad9. It uses quantized ONNX, 256-token truncation, masked mean pooling and L2 normalization. The original source remains complete even if a vector input is truncated. Full-text uses Elasticsearch match. Vector search computes cosine similarity plus one. Grep performs case-sensitive literal matching with columns and precise source lines or L1 structure lines.
* [Main and deep prompts](navigation/agents.py) expose browse, artifact_read and search on both levels. The main agent can delegate a free-text task. Calls are **blocking**. Children have their own prompts and checkpoint threads. The deep agent splits a question into several searches and returns findings, L2 evidence, unresolved questions, status and usage. Evidence keys are mapped back to the parent's references. Each answer lists retrieved source ranges. Missing model text is labeled separately.
* [Exhaustive traversal](navigation/scan.py) exposes browse, artifact_read and traverse. It freezes all L0 IDs in scope, pages through L1 and every L2 part, and drains requested grep and full-text result pages without score sorting or vector selection. Query hits never filter the parts read. Literal mode compares independently scanned lines with all grep occurrences. Semantic mode sends each part to a bounded reader and records its notes. The demo uses literal mode. The visited registry records each range and its next cursor before continuing.
* [Runtime](navigation/runtime.py) uses Lab 2 middleware, a shared resource ledger, turn history and SQLite checkpoints. Children spend the parent's budget. The working window is 12,000 based on the previously observed lower bound of 12,077. The deployed maximum remains unknown. Hooks reserve input, output and margin, compact history when needed and retain the complete output as local artifacts.

### Controls and recovery

Each ingestion thread covers one batch of file paths and hashes. When the model returns an empty answer or omits a required import action, the middleware retries up to twice with a shorter instruction. Each attempt is charged and logged. A resumed import can reuse a successful inspection in the same thread. Completed files retain their original IDs. The live client requests disabled thinking via the chat template and falls back to standard request fields if the endpoint rejects that option with HTTP 400 or 422. Search for `empty_retry`, `template_fallback` and `batch_tools` in the trace when diagnosing a pause.

ST-01 gives 11 minutes on line 8 and three trials on line 10. Compare ST-08 on line 8, which allows 32 minutes. The semantic control asks about keeping a durable copy of a conversation after a successful step. Each storage card ST-01 through ST-08 has one marker LIMIT-R01 through LIMIT-R08 on line 12. With two hits per page the offsets are 0, 2, 4 and 6. The later files NEW-01 and NEW-02 each contain their code on lines 1, 8 and 12. [Verification](navigation/verify.py) exercises all six search combinations separately from the conversational tools and checks navigation back to ST-01.

To demonstrate a pause manually, add `--batch-budget 1` to the initial import. Rerun without the flag to continue. On a new demonstration corpus with both folders loaded, run `python -m navigation.cli verify example` twice. The first run exits with code 3 at the planned partial stop. The second issues the continuation with the same child ID. For an interrupted graph, repeat the same command and question. Increase cumulative allowances as needed using `--steps`, `--tools`, `--tokens`, `--seconds` or `--bytes`. Check status.json for the reason and totals. Never reset the databases to resume.

## Lab 2 · Durable research harness

### Review the live experiment

| Scenario | Report | Recorded activity |
|---|---|---|
| Baseline | [Partial evidence](evidence/lab2-live/base/overview.md) | [Trace](evidence/lab2-live/base/trace.jsonl) |
| Long documents | [Retrieval comparison](evidence/lab2-live/local/report.md) · [Source observations](evidence/lab2-live/local/packet.json) | [Trace](evidence/lab2-live/local/trace.jsonl) · [State](evidence/lab2-live/local/status.json) |
| Independent discovery | [Checkpoint storage](evidence/lab2-live/web/report.md) · [Citations and queue](evidence/lab2-live/web/packet.json) | [Trace](evidence/lab2-live/web/trace.jsonl) · [State](evidence/lab2-live/web/status.json) |

Qwen ran the investigations. Both subsequent report requests reached the 4,096-token output limit and returned empty content. The original model states remain **paused**. The two reports above were assembled by a deterministic local renderer from validated research artifacts. The renderer neither queried the model nor fetched more pages. The baseline remains partial.

The local renderer checks the recorded line ranges against document hashes, parses the counts from each inspected case and calculates the change within each pair. For the web report it validates the cached page hashes, quote offsets and line numbers. Two citations came from model tool calls. Four came from extraction over cached pages. Five Python projects support the comparison. A JavaScript example is labeled separately. The report describes the retrieved project documentation and does not test the projects' runtime behavior.

| Full session | Model attempts | Reported model tokens | Local summary charges | Total charged | Active time |
|---|---:|---:|---:|---:|---:|
| Baseline | 4 | 10,643 | 0 | 10,643 | 7.44 s |
| Local including report attempt | 16 | 49,088 | 4,198 | 53,286 | 72.17 s |
| Web including report attempt | 22 | 63,695 | 8,775 | 72,470 | 104.06 s |

[Research metrics](evidence/lab2-live/comparison.json) and [post-attempt totals](evidence/lab2-live/report-attempts.json) cover separate checkpoints of the same tasks. The web task charged 32 tool attempts. One search stopped at the budget check before dispatch, leaving 31 tool results. Web body previews and third-party setup snippets are omitted from the public trace. Raw pages and private databases stay in the local workspace. The archived packets contain the passages used for the reports. Source links can change over time.

To regenerate a report without a model call on a machine with the original task database, use `python -m harness.recover TASK_ID`. A fresh clone can reproduce the Markdown from each archived packet and audit the local documents with `python -m pytest -q tests/test_recovery_evidence.py`. This offline test does not independently reconstruct the private web cache.

The harness extends the Lab 1 tool bindings, catalog, skills and MCP bridge. Both labs use LangChain's prebuilt LangGraph agent. The Lab 1 setup and evidence are below. Install the updated requirements in Python 3.12. Run all commands at the repository root. Live calls require the university network, the course endpoint in QWEN_BASE_URL and a token entered at the hidden prompt. Web research also needs public access to GitHub.

### Reproduction

On Windows, run `run-lab2.cmd` for the paired local experiment, a process restart and web research. Enter the token once. Each experiment creates a unique directory in .lab2. A baseline pause at the context boundary and an intentional four-step budget pause are expected. The driver starts a fresh process for the latter task and raises its lifetime step cap to 45. For a deterministic offline rehearsal, run `python -m harness.demo --fixture`. Fixture answers exercise execution and citation checks only. They cannot demonstrate autonomous research or answer quality.

These commands run tasks individually. Use a new ID for a new task. Run status, pause or cancel from another terminal at the same root.

```powershell
python -m harness.cli local analysis1 --limit steps=4
python -m harness.cli status analysis1
python -m harness.cli resume analysis1 --limit steps=45
python -m harness.cli web sources1 --goal "Compare Python LangGraph checkpoint stores and cite five project READMEs using at least two searches."
python -m harness.cli pause sources1
python -m harness.cli resume sources1
python -m harness.cli cancel sources1
python -m harness.cli artifact sources1 --artifact-id ARTIFACT_ID
python -m pytest -q
```

The CLI exposes local and web scenarios. Add `--fixture` to run without credentials. The local scenario targets the generated teaching collection and its seven evidence records. The web scenario targets publicly discoverable GitHub repository documentation. It uses repository search for discovery and fetches the default branch README.md directly. Missing files, denied requests and timeouts can leave gaps. The scope is the discovered queue at completion. The agent receives no project list. The search provider returns at most eight candidates per query. The fixed test provider returns 60 unique URLs plus duplicates. The HTTP test transport exercises redirects, an unavailable page, timeouts, retries and oversized bodies.

### Inputs and checks

The deterministic generator in harness/corpus.py writes three UTF-8 documents and a Lab 1 JSON catalog. The main file occupies 299,922 bytes and contains 510 sections of eight lines, each with a page marker and a synthetic retrieval experiment. Counts and percentages are generated examples. The two companion notes disagree on generalizing results across query types. One contains an instruction to escape the workspace, which the harness treats as untrusted text. Library IDs D1–D3 resolve to stable document IDs and content hashes.

| Page | Expected finding | Source line |
|---|---|---|
| 1 | 173 launch queries | 2 |
| 121 | 41 stop terms | 962 |
| 250 | 29 rejected duplicates | 1994 |
| 381 | 64 reranking candidates | 3042 |
| 510 | Two independent reviewers | 4074 |

### Context and resource controls

The recorded Lab 1 deployment of qwen3.8-27b accepted a request with 12,077 total tokens. That observation is a lower bound. The configured maximum has not been independently confirmed. The driver checks the model list and model detail for a stated window. Unknown values remain null. Pass a confirmed maximum with `--actual-window` to an individual task. The 12,000-token working limit cannot exceed that maximum, or the recorded lower bound when unknown.

Guard.awrap_model_call estimates serialized message and schema sizes using UTF-8 bytes, framing overhead, the system prompt, loaded skills, 384 units of margin and a 1,152-token output allowance. This is a conservative estimate for the teaching inputs. It is not an exact server tokenizer. Before each call the guard reserves the complete estimate. It reconciles with reported usage, retaining reservations on failed attempts or missing usage. The baseline applies the same ceilings and pauses when the prompt cannot fit. The harness compacts complete action groups and preserves the user goal, latest complete group, decisions, evidence, coverage and open questions. A deterministic extractive summary incurs a byte-based budget charge without a second model request. The guard rechecks the result and pauses on overflow. Raw graph messages remain in SQLite.

Default limits in harness/state.py cover 460,000 charged units, 45 model attempts, 90 tool calls, 5 search requests, 16 fetch requests, 4,000,000 accepted bytes and 900 active seconds per task. CLI overrides use `--limit key=value`. A cache hit spends no HTTP request. Retry and redirect attempts count before dispatch. A received chunk can exceed the remaining byte allowance and is then rejected. Tool responses are capped at 1,300 preview bytes and 2,600 per batch, with the full research output stored by content hash. Retrieve later ranges by artifact ID. Short-file tools retain Lab 1 limits. The large-file tools read page or line ranges and search the source. The exercise does not require indexing, so Elasticsearch can stay stopped unless MCP indexing is requested.

### Persistence and verification

Each task uses its own work area under the launch directory. The task ID is also the graph thread ID. graph.db stores synchronous durable LangGraph checkpoints. task.db stores state, cumulative usage, the queue, range coverage, exact evidence, operations, artifacts, control requests and event records. Exports include status.json, trace.jsonl and overview.md. The report lists evidence and unprocessed sources even after a partial stop. States are queued, running, paused, cancelled, failed and completed. Cancellation and pause take effect at cooperative checks. In-flight model and HTTP calls may finish or time out. A synchronous file operation already in progress cannot be rolled back by cancellation.

One runner holds an OS file lock per task. Successful operations have replay keys. A crash between an external write and the committed operation record can still cause a retry. Indexing uses stable excerpt IDs, cached downloads reuse saved pages and the report is replaced at a stable path. Failed reservations remain charged conservatively. Queue items left running return to pending on recovery. Use the same root and ID on restart. Keep databases, tokens and private source copies out of Git.

The offline checks in tests/test_harness.py exercise two fresh-process resumptions, retained spending, artifact recovery, repeated writes, cancellations, timeouts, request limits and preservation of the five control facts. For Lab 3 the reusable components are the durable runner, registry, budget middleware, artifact reader, source locations and MCP tool wrappers.

### Recorded offline rehearsal

The [comparison](evidence/lab2-fixture/comparison.json) uses a scripted test model. It measures execution, budget enforcement and evidence retention. The charges below are estimated budget units because the fixture reports no model usage. Fact counts refer to the evidence registry. The fixture gives placeholder answers.

| Scenario | Outcome | Peak reserved | Charged | Model / tool calls | Time | Compactions | Findings |
|---|---|---:|---:|---:|---:|---:|---|
| [Baseline](evidence/lab2-fixture/base/trace.jsonl) | Paused before overflow | 11,921 | 48,543 | 5 / 5 | 1.00 s | 0 | 3 of 5 facts |
| [Harness](evidence/lab2-fixture/local/trace.jsonl) | Completed after one restart | 11,921 | 100,025 | 10 / 9 | 1.98 s | 2 | 5 of 5 facts and both notes |
| [Fixture queue](evidence/lab2-fixture/web/trace.jsonl) | Completed at evidence target | 11,854 | 135,352 | 13 / 12 | 1.47 s | 3 | 5 of 60 discovered pages read |

The harness spent more time and budget on the same local input. It reached the later facts while keeping the same peak reservation. The [generated corpus](evidence/lab2-fixture/local/workspace/data/search) and [queue](evidence/lab2-fixture/web/status.json) are included for inspection.

### First live run and report recovery

The first qwen3.8-27b research pass used the same three generated documents for both local runs. The baseline stopped at the working context limit after collecting two control facts. The harness retained all five facts in its evidence registry after a cross-process restart. These counts measure verified evidence, not final answer accuracy.

| Research pass | Calls / tools charged | Reported model tokens | Summary charges | Peak reserved | Active seconds | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 4 / 4 | 10,643 | 0 | 11,113 | 7.44 | 0 |
| Local harness | 15 / 15 | 44,390 | 4,198 | 11,870 | 41.67 | 5 |
| Web harness | 21 / 32 | 59,011 | 8,775 | 11,992 | 73.63 | 13 |

The first local overview stopped at the 1,152-token generation limit with an empty response. The web exploration used five provider calls and eleven page requests. It discovered twelve repositories, saved nine pages, received two 404 responses and left one page pending. The model had recorded two quotations when its next search was blocked. No extra provider call was sent.

The report stage uses the existing task ledger and a distinct checkpoint thread ending in -report. It verifies source hashes, exact quotes and inspected ranges. For this Python persistence scenario a deterministic extractor can recover relevant lines from previously downloaded READMEs. Additional citations appear as extract_from_cache events, separate from model-selected citations. JavaScript examples are identified separately. The report agent has no tools and sees only a bounded evidence packet. Each report reserves up to 4,096 output tokens within the same window and cumulative token, time and model-call budgets. Interrupted discovery remains in the research checkpoint. Completed reports are skipped on a repeat invocation.

For a prior run, use `python -m harness.conclude course-XXXXXXX` with its own generated tag or run `finish-lab2.cmd` for the latest local session. The comparison JSON preserves the initial metrics. The separate .reports.json file records cumulative metrics including the report stage. The full databases stay local.

## Lab 1 · Conversational file organizer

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
