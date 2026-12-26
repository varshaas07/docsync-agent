# AI Documentation Generator — build plan for Varsha
Working name: DocSync Agent

One line: "An agent that watches git commits/PRs, detects when code changes make docs stale, and opens a PR updating README/API docs — with an eval harness measuring doc accuracy."

## Why this fits Varsha
Agents + GitHub + LLM (FDE/agent-role signal), runs on her own secure-enterprise-rag repo as live proof, reuses LangChain/RAG + evals skills. New skills earned honestly: GitHub API/webhooks, AST parsing, CI.

## How it works
1. Trigger: GitHub webhook on push/PR merge (MVP: CLI run on a local repo diff).
2. Read: git diff, changed files, commit messages, PR description/comments (GitHub API).
3. Analyse: AST-parse changed Python functions/classes (signatures, docstrings); map changed symbols -> doc sections that mention them (README headings, API docs).
4. Generate: LLM drafts only the affected doc sections, grounded in the diff + existing docs (RAG over repo docs), with citations to changed files/lines. No free-form rewriting of untouched sections.
5. Verify (her evals twist): check every claim in the draft against code (function exists, params match, endpoint exists); flag unverifiable claims instead of publishing them.
6. Output: opens a PR "docs: sync with <commit>" with a summary of what changed and why; human merges. Never pushes to main directly.

## MVP (weekend, ~2 x 3h) — no webhook yet
- CLI: `python3 docsync.py --repo <path> --since HEAD~1`
- git diff via subprocess; AST extraction for Python; section mapping by symbol name search in Markdown.
- LLM call behind an interface (works with her Gemini key; offline extractive fallback for tests).
- Writes updated Markdown to a branch-ready folder + change summary; unit tests with a fixture repo (change a function signature -> doc section updated; unrelated section untouched).
- Run it on secure-enterprise-rag itself; keep the generated PR/diff as demo evidence.

## V2 (after MVP works)
- GitHub App/webhook + PR comments via API; multi-language (JS/TS) parsing; doc-coverage report (% public functions documented); stale-doc detector score per file.

## Evals (reuse Secure RAG Evals pattern)
- 30 fixture changes with known correct doc updates: section-detection accuracy, claim-verification pass rate, hallucinated-claim rate (target 0 published), latency/cost per run.
- Report measured numbers only.

## Interview story
"Docs go stale because updating them is manual. My agent reads the diff and PR context, finds affected doc sections, drafts grounded updates, verifies every claim against the code, and opens a PR — measured on 30 fixture changes with X% section accuracy and zero hallucinated claims published."
Fill X only from real runs.

## Guardrails
- Human-in-the-loop PR, never auto-merge. Secrets via env, never committed. Cost cap per run; cache repo-doc embeddings.
