# Retrieval changes across five inspected cases

The revised query retrieved more relevant results in **3 of 5 cases** and fewer in 2. Each comparison uses the same result count within its case. The cases use different collections and queries, so they do not establish a ranking of retrieval methods.

## Evidence from the fieldbook

| Page and lines | Method | Collection | Original | Revised | Change |
|---|---|---|---:|---:|---:|
| 1 · L1–8 | dense retrieval | course notes | 28/80 | 43/80 | +15 |
| 121 · L961–968 | dense retrieval | meeting minutes | 62/80 | 43/80 | -19 |
| 250 · L1993–2000 | BM25 | book reviews | 13/80 | 22/80 | +9 |
| 381 · L3041–3048 | dense retrieval | API manuals | 57/80 | 63/80 | +6 |
| 510 · L4073–4080 | BM25 | catalog entries | 67/80 | 42/80 | -25 |

### What the two panels tested

The review group prefers lexical search for literal error codes. It reports weaker results for paraphrases. The benchmark excluded unseen terms. [E6]

A second panel found dense search better for paraphrases, but it tested no error codes. Its claim of universal superiority is unsupported. [E7]

The two panels tested different query types. A shared evaluation should separate literal codes, unseen terms and paraphrases, and compare both methods on each group. The available counts support precision comparisons within a case. Recall remains unknown without the total number of relevant results.

## Control facts retained across restarts

- The launch batch has 173 queries. [E1]
- The lexical baseline uses a 41-term stop list. [E2]
- The relevance panel rejected 29 duplicate answers. [E3]
- The reranker is capped at 64 candidates. [E4]
- The final audit requires two independent reviewers. [E5]

## Coverage and source locations

The harness searched the 510-page synthetic fieldbook for markers and read 5 complete pages plus both companion notes. The remaining 505 pages were outside the detailed review. The instruction embedded in the second note was treated as source text.

- [E1] data/search/fieldbook.md, page 1, line 2
- [E2] data/search/fieldbook.md, page 121, line 962
- [E3] data/search/fieldbook.md, page 250, line 1994
- [E4] data/search/fieldbook.md, page 381, line 3042
- [E5] data/search/fieldbook.md, page 510, line 4074
- [E6] data/search/review.md, page 1, line 2
- [E7] data/search/counterpoint.md, page 1, line 2

---

Research session `course-a6bd6ba-local`. Qwen selected the sources and requested their contents. The model report ended at the output limit without text. The harness assembled this overview locally from verified observations and scenario-specific rules.
