# DocSync Agent — AI documentation generator (MVP)

## In simple words
When a programmer changes code, the instruction book for that code (the docs)
becomes wrong, and nobody updates it because it is boring. DocSync watches
what changed, finds which doc pages mention the changed code, rewrites only
those parts to match the new code, double-checks everything it wrote is true,
and shows you the result for approval. It never edits your repo directly
unless you pass `--apply`.

## What it does (technical)
1. **Diff** — `git diff <ref>` via subprocess, or a unified-diff file.
2. **AST analysis** — parses changed Python files; finds added/changed/removed
   functions and classes with signatures and docstrings. In `--since` mode it
   compares against the old version from `git show`.
3. **Section mapping** — splits Markdown docs into heading sections and maps
   each changed symbol to sections that mention it (word-boundary match, so
   `add` does not match inside other words).
4. **Grounded drafting** — replaces stale `` `name(old, params)` `` mentions
   with the current signature and inserts a managed
   `<!-- docsync:name -->` block restating signature + docstring. Untouched
   sections are left byte-identical.
5. **Claim verification** — every drafted signature claim is checked against
   the current code (symbol exists, parameter names match). Unverifiable or
   hallucinated claims are flagged in the summary and **not published**.
   Removed symbols produce a stale-section warning instead.
6. **Output** — updated docs + `SUMMARY.md`/`summary.json` in an output
   folder (branch/PR-ready). Human reviews; nothing auto-merges.

Drafting is behind an interface: the default `TemplateDrafter` is offline and
extractive (signature + docstring only — honestly, not an LLM).
`--drafter llm` uses an OpenAI-compatible endpoint via
`DOCSYNC_LLM_API_KEY` / `DOCSYNC_LLM_BASE_URL` / `DOCSYNC_LLM_MODEL`; its
output passes through the same verification. No LLM was used in the measured
results below.

## Run it
```bash
python3 docsync.py --repo <path> --since HEAD~1          # git mode
python3 docsync.py --repo tests/fixtures/repo \
    --diff-file tests/fixtures/change.diff               # offline demo fixture
python3 docsync.py --repo <path> --all                   # coverage/demo mode
python3 tests/test_docsync.py                            # 13 tests
python3 evals/run_doc_evals.py                           # 30-case evals
```
Options: `--out <dir>` (default `docsync-output/`), `--apply` (write in
place), `--drafter template|llm`. Pure Python stdlib; no API key needed.

## Measured results (actually run, offline)
30 fixture changes (add/rename param, change default, docstring change,
remove function, add function × 5 symbol sets), each with one known expected
doc-section update — see [evals/REPORT.md](evals/REPORT.md):

- Section-detection accuracy: **100% (30/30)**
- Claim-verification pass rate: **100% (30 verified, 0 flagged)**
- Hallucinated claims published: **0**
- Latency: ~1 ms mean per case on this machine (see report for the run)

Demo on the Secure Enterprise RAG repo copy (`--all`, read-only,
`demo-output/`): detected **25 symbols** in `app.py`, but its README is
prose and mentions none of them by name, so **no doc section was proposed**.
That is a real finding: DocSync needs an API-reference-style doc (or V2
coverage mode that drafts one) to sync against.

## Honest limitations
- Python + Markdown only in the MVP; symbol mapping is name-mention based.
- Offline drafter is template/extractive, not generative; LLM path is
  implemented behind the interface but unmeasured (no key used).
- Evals are synthetic fixtures — they validate detection/mapping/verification,
  not production doc quality.
- GitHub webhook/App, PR creation, multi-language parsing: **V2, not built.**
  MVP output is a folder you turn into a PR yourself.

## Interview story
"Docs go stale because updating them is manual. My agent reads the diff,
AST-parses changed Python symbols, maps them to the Markdown sections that
mention them, drafts grounded updates, verifies every claim against the code
before publishing, and outputs a reviewable change summary. On 30 fixture
changes: 100% section-detection accuracy, zero hallucinated claims published.
Run on my own RAG repo it found 25 symbols and honestly reported the README
has no API reference to sync — which is the V2 coverage feature."
