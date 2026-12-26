# DocSync evals — report

30 fixture changes (6 kinds x 5 symbol sets: add param, rename param, change
default, docstring change, remove function, add function), each in a temp repo
with 3 functions / 3 doc sections and one known expected section update.
Offline template drafter; no LLM used.

| Metric | Result |
|---|---|
| Section-detection accuracy | 100.0% (30/30) |
| Claim-verification pass rate | 100.0% (30 verified, 0 flagged) |
| Hallucinated claims published | 0 |
| Latency mean / p95 | 0.94 ms / 2.18 ms |

Failures: none.

Honest limits: synthetic fixtures, Python + Markdown only, template drafter
restates signature+docstring (no LLM generation measured). Numbers validate
the detection/mapping/verification harness, not production doc quality.
Reproduce: `python3 evals/run_doc_evals.py`. Per-case detail: `results.json`.
