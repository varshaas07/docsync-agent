#!/usr/bin/env python3
"""DocSync Agent MVP — keep Markdown docs in sync with Python code changes.

Pipeline: git diff -> AST symbol extraction -> symbol-to-doc-section mapping
-> grounded draft (template offline / LLM optional) -> claim verification
-> updated docs in an output folder + change summary. Never edits the target
repo in place unless --apply is passed. Pure Python stdlib.
"""
from __future__ import annotations
import argparse, ast, json, os, re, subprocess, sys, time, urllib.request
from dataclasses import dataclass, field, asdict
from pathlib import Path

# ---------- symbols ----------
@dataclass
class Symbol:
    name: str; qualname: str; kind: str; params: list; signature: str
    docstring: str = ""; lineno: int = 0; file: str = ""; end_lineno: int = 0; header_end: int = 0
    change: str = "changed"  # added | changed | removed

def _params(node):
    a = node.args; out = []
    pos = list(a.posonlyargs) + list(a.args)
    defaults = [None]*(len(pos)-len(a.defaults)) + list(a.defaults)
    for arg, d in zip(pos, defaults):
        out.append(arg.arg if d is None else f"{arg.arg}={ast.unparse(d)}")
    if a.vararg: out.append("*"+a.vararg.arg)
    for arg, d in zip(a.kwonlyargs, a.kw_defaults):
        out.append(arg.arg if d is None else f"{arg.arg}={ast.unparse(d)}")
    if a.kwarg: out.append("**"+a.kwarg.arg)
    return out

def extract_symbols(source: str, filename: str = "") -> dict:
    """qualname -> Symbol for every function/class in Python source."""
    try: tree = ast.parse(source)
    except SyntaxError: return {}
    out = {}
    def visit(node, prefix=""):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = prefix + child.name; params = _params(child)
                out[q] = Symbol(child.name, q, "function", params,
                    f"{child.name}({', '.join(params)})",
                    (ast.get_docstring(child) or "").strip(), child.lineno, filename,
                    child.end_lineno or child.lineno,
                    (child.body[0].end_lineno if child.body and isinstance(child.body[0], ast.Expr) else child.lineno))
                visit(child, q + ".")
            elif isinstance(child, ast.ClassDef):
                q = prefix + child.name
                init = next((c for c in child.body if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) and c.name == "__init__"), None)
                params = _params(init)[1:] if init else []  # drop self
                out[q] = Symbol(child.name, q, "class", params,
                    f"{child.name}({', '.join(params)})",
                    (ast.get_docstring(child) or "").strip(), child.lineno, filename,
                    child.end_lineno or child.lineno,
                    (child.body[0].end_lineno if child.body and isinstance(child.body[0], ast.Expr) else child.lineno))
                visit(child, q + ".")
            else:
                visit(child, prefix)
    visit(tree)
    return out

def param_names(params):
    return [re.split(r"[=]", p.lstrip("*"))[0].strip() for p in params]

# ---------- diff ----------
def parse_diff(diff_text: str) -> dict:
    """path -> {'added': [(new_lineno, text)], 'removed': [text]}"""
    files, cur, new_line = {}, None, 0
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:].strip(); files.setdefault(cur, {"added": [], "removed": []})
        elif line.startswith("@@"):
            m = re.search(r"\+(\d+)", line); new_line = int(m.group(1)) if m else 0
        elif cur and line.startswith("+") and not line.startswith("+++"):
            files[cur]["added"].append((new_line, line[1:])); new_line += 1
        elif cur and line.startswith("-") and not line.startswith("---"):
            files[cur]["removed"].append(line[1:])
        elif cur and not line.startswith("\\"):
            new_line += 1
    return files

def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""

def changed_symbols(repo: Path, diff_text: str, since: str | None) -> list:
    """Symbols added/changed/removed in .py files touched by the diff."""
    changed = []
    for path, hunks in parse_diff(diff_text).items():
        if not path.endswith(".py"): continue
        full = repo / path
        new_src = full.read_text(errors="ignore") if full.exists() else ""
        new_syms = extract_symbols(new_src, path)
        if since:
            old_src = git(repo, "show", f"{since}:{path}")
            old_syms = extract_symbols(old_src, path) if old_src else {}
            for q, s in new_syms.items():
                if q not in old_syms:
                    s.change = "added"; changed.append(s)
                elif (s.signature, s.docstring) != (old_syms[q].signature, old_syms[q].docstring):
                    s.change = "changed"; changed.append(s)
            for q, s in old_syms.items():
                if q not in new_syms:
                    s.change = "removed"; changed.append(s)
        else:
            # diff-file mode: symbols whose def line / body intersects added
            # lines, or whose name appears in added/removed def lines.
            added_lines = {n for n, _ in hunks["added"]}
            touched_names = set()
            for _, t in hunks["added"]:
                m = re.match(r"\s*(?:async\s+)?(?:def|class)\s+(\w+)", t)
                if m: touched_names.add(m.group(1))
            removed_names = set()
            for t in hunks["removed"]:
                m = re.match(r"\s*(?:async\s+)?(?:def|class)\s+(\w+)", t)
                if m: removed_names.add(m.group(1))
            # body intersection: symbol span approximated by next symbol start
            starts = sorted((s.lineno, q) for q, s in new_syms.items())
            for i, (start, q) in enumerate(starts):
                end = starts[i+1][0] - 1 if i + 1 < len(starts) else 10**9
                s = new_syms[q]
                if s.name in touched_names or any(start <= n <= end for n in added_lines):
                    # only count if an added line is inside this symbol and
                    # (def touched or added line is in its header/docstring area
                    # or signature) -- keep simple: def/docstring/signature lines
                    header = set(range(start, (s.header_end or start) + 1))
                    if s.name in touched_names or added_lines & header:
                        s.change = "added" if s.name in removed_names and False else "changed"
                        changed.append(s)
            for name in removed_names:
                if name not in {s.name for s in new_syms.values()}:
                    changed.append(Symbol(name, name, "function", [], f"{name}()", file=path, change="removed"))
    changed = [s for s in changed if not (s.name.startswith('__') and s.name.endswith('__'))]
    # de-dupe by qualname+file, prefer non-removed
    seen = {}
    for s in changed: seen.setdefault((s.file, s.qualname), s)
    return list(seen.values())

def all_symbols(repo: Path) -> list:
    out = []
    for py in sorted(repo.rglob("*.py")):
        if any(p in {".git", "__pycache__", "evals", "tests"} for p in py.parts): continue
        for s in extract_symbols(py.read_text(errors="ignore"), str(py.relative_to(repo))).values():
            if s.name.startswith('__'): continue
            s.change = "changed"; out.append(s)
    return out

# ---------- markdown sections ----------
@dataclass
class Section:
    heading: str; level: int; lines: list = field(default_factory=list)
    @property
    def text(self): return "\n".join(self.lines)

def split_sections(md: str) -> list:
    sections, cur = [], Section("", 0, [])
    in_fence = False
    for line in md.splitlines():
        if line.strip().startswith("```"): in_fence = not in_fence
        m = None if in_fence else re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            sections.append(cur); cur = Section(m.group(2).strip(), len(m.group(1)), [line])
        else:
            cur.lines.append(line)
    sections.append(cur)
    return [s for s in sections if s.lines]

def mentions(section_text: str, name: str) -> bool:
    return re.search(r"(?<![\w.])" + re.escape(name) + r"(?![\w])", section_text) is not None

# ---------- drafting ----------
@dataclass
class Claim:
    symbol: str; params: list; kind: str = "signature"  # signature | removed

class TemplateDrafter:
    """Offline extractive/template drafter. NOT an LLM: it only restates the
    real signature + docstring from the code, so it cannot invent behaviour."""
    name = "template (offline, extractive — not an LLM)"
    def draft_block(self, sym: Symbol):
        if sym.change == "removed":
            return (f"> ⚠️ DocSync: `{sym.name}` was removed from `{sym.file}` — "
                    f"this section may be stale.", [Claim(sym.name, [], "removed")])
        first = sym.docstring.splitlines()[0] if sym.docstring else ""
        body = f"`{sym.signature}`" + (f" — {first}" if first else "")
        return body, [Claim(sym.name, param_names(sym.params))]

class LLMDrafter:
    """Optional OpenAI-compatible LLM drafter. Only used with --drafter llm
    and DOCSYNC_LLM_API_KEY / DOCSYNC_LLM_BASE_URL / DOCSYNC_LLM_MODEL set.
    Its output still passes through the same claim verification."""
    name = "llm (OpenAI-compatible endpoint)"
    def __init__(self):
        self.key = os.environ.get("DOCSYNC_LLM_API_KEY", "")
        self.base = os.environ.get("DOCSYNC_LLM_BASE_URL", "https://api.openai.com/v1")
        self.model = os.environ.get("DOCSYNC_LLM_MODEL", "")
        if not self.key or not self.model:
            raise RuntimeError("--drafter llm needs DOCSYNC_LLM_API_KEY and DOCSYNC_LLM_MODEL env vars")
        self.fallback = TemplateDrafter()
    def draft_block(self, sym: Symbol):
        prompt = (f"Write one Markdown line documenting this Python {sym.kind}. "
                  f"Start with `{sym.signature}` exactly. Docstring: {sym.docstring!r}. "
                  f"Do not invent behaviour not in the docstring.")
        req = urllib.request.Request(self.base.rstrip("/") + "/chat/completions",
            data=json.dumps({"model": self.model, "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            text = json.load(r)["choices"][0]["message"]["content"].strip()
        return text, [Claim(sym.name, param_names(sym.params))]

# ---------- verification ----------
def verify_claims(claims, current_symbols: dict, removed_names: set):
    """current_symbols: name -> Symbol (current code). Returns (ok, flagged)."""
    ok, flagged = [], []
    for c in claims:
        if c.kind == "removed":
            (ok if c.symbol in removed_names and c.symbol not in current_symbols else flagged).append(c)
        elif c.symbol not in current_symbols:
            flagged.append(c)  # hallucinated symbol
        elif param_names(current_symbols[c.symbol].params) != c.params:
            flagged.append(c)  # params don't match code
        else:
            ok.append(c)
    return ok, flagged

def extract_claims_from_text(text: str):
    """Signature claims like `name(a, b=1)` in drafted text."""
    claims = []
    for name, args in re.findall(r"`(\w+)\(([^)]*)\)`", text):
        params = [a.strip().split("=")[0].strip().lstrip("*") for a in args.split(",") if a.strip()]
        claims.append(Claim(name, params))
    return claims

# ---------- pipeline ----------
def run_pipeline(repo: Path, symbols: list, drafter=None, md_files=None):
    drafter = drafter or TemplateDrafter()
    t0 = time.perf_counter()
    current = {}
    for py in sorted(repo.rglob("*.py")):
        if any(p in {".git", "__pycache__"} for p in py.parts): continue
        for s in extract_symbols(py.read_text(errors="ignore"), str(py.relative_to(repo))).values():
            current.setdefault(s.name, s)
    removed_names = {s.name for s in symbols if s.change == "removed"}
    if md_files is None:
        md_files = [p for p in sorted(repo.rglob("*.md"))
                    if not any(x in {".git", "__pycache__", "docsync-output"} for x in p.parts)]
    results = []  # per doc file
    for md in md_files:
        original = md.read_text(errors="ignore")
        sections = split_sections(original)
        file_report = {"file": str(md.relative_to(repo)), "sections": []}
        changed_any = False
        for sec in sections:
            hit = [s for s in symbols if mentions(sec.text, s.name)]
            if not hit: continue
            new_lines = list(sec.lines); sec_claims, flagged = [], []
            for sym in hit:
                block, claims = drafter.draft_block(sym)
                # also verify any signature claims inside the drafted text
                all_claims = claims + [c for c in extract_claims_from_text(block)
                                       if c.symbol != sym.name]
                ok, bad = verify_claims(all_claims, current, removed_names)
                sec_claims += ok; flagged += bad
                if bad:
                    continue  # do not publish unverified draft
                # replace stale signature mentions name(...) with current one
                if sym.change != "removed":
                    pat = re.compile(r"`" + re.escape(sym.name) + r"\([^)]*\)`")
                    new_lines = [pat.sub(f"`{sym.signature}`", l) for l in new_lines]
                marker = f"<!-- docsync:{sym.name} -->"
                block_lines = [marker, block, f"<!-- /docsync:{sym.name} -->"]
                # replace existing managed block or append
                txt = "\n".join(new_lines)
                m = re.search(re.escape(marker) + r".*?<!-- /docsync:" + re.escape(sym.name) + r" -->", txt, re.S)
                if m:
                    txt = txt[:m.start()] + "\n".join(block_lines) + txt[m.end():]
                    new_lines = txt.splitlines()
                else:
                    if new_lines and new_lines[-1].strip(): new_lines.append("")
                    new_lines += block_lines
                changed_any = True
            if new_lines != sec.lines or flagged:
                file_report["sections"].append({
                    "heading": sec.heading or "(preamble)",
                    "symbols": [s.name for s in hit],
                    "claims_verified": [asdict(c) for c in sec_claims],
                    "claims_flagged": [asdict(c) for c in flagged]})
                sec.lines = new_lines
        if changed_any:
            file_report["updated_text"] = "\n".join(l for s in sections for l in s.lines) + "\n"
        if file_report["sections"]:
            results.append(file_report)
    return {"drafter": drafter.name, "symbols_changed": [asdict(s) for s in symbols],
            "files": results, "latency_ms": round((time.perf_counter()-t0)*1000, 2)}

def write_output(repo: Path, report: dict, out: Path, apply: bool = False):
    out.mkdir(parents=True, exist_ok=True)
    lines = ["# DocSync change summary", "",
             f"Drafter: {report['drafter']}", f"Latency: {report['latency_ms']} ms", "",
             "## Changed symbols"]
    for s in report["symbols_changed"]:
        lines.append(f"- `{s['signature']}` ({s['change']}, {s['file']})")
    if not report["symbols_changed"]: lines.append("- none detected")
    lines += ["", "## Doc sections updated / flagged"]
    any_sec = False
    for f in report["files"]:
        for sec in f["sections"]:
            any_sec = True
            lines.append(f"- `{f['file']}` § {sec['heading']}: symbols {', '.join(sec['symbols'])}; "
                         f"{len(sec['claims_verified'])} claim(s) verified, "
                         f"{len(sec['claims_flagged'])} flagged (not published)")
        if "updated_text" in f:
            dest = (repo / f["file"]) if apply else (out / f["file"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(f["updated_text"])
    if not any_sec: lines.append("- none — no doc section mentions a changed symbol")
    summary = "\n".join(lines) + "\n"
    (out / "SUMMARY.md").write_text(summary)
    slim = {k: v for k, v in report.items()}
    slim["files"] = [{k: v for k, v in f.items() if k != "updated_text"} for f in report["files"]]
    (out / "summary.json").write_text(json.dumps(slim, indent=2))
    return summary

def main(argv=None):
    ap = argparse.ArgumentParser(description="DocSync Agent MVP")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--since", help="git ref to diff against, e.g. HEAD~1")
    ap.add_argument("--diff-file", help="unified diff file (testing without git history)")
    ap.add_argument("--all", action="store_true", help="treat every symbol as changed (coverage/demo mode)")
    ap.add_argument("--out", default="docsync-output")
    ap.add_argument("--apply", action="store_true", help="write updated docs in place (default: output folder only)")
    ap.add_argument("--drafter", choices=["template", "llm"], default="template")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    if a.all:
        symbols = all_symbols(repo)
    elif a.diff_file:
        symbols = changed_symbols(repo, Path(a.diff_file).read_text(), since=None)
    elif a.since:
        diff = git(repo, "diff", a.since, "--", "*.py")
        if not diff:
            diff = git(repo, "diff", a.since)
        symbols = changed_symbols(repo, diff, since=a.since)
    else:
        ap.error("one of --since, --diff-file or --all is required")
    drafter = LLMDrafter() if a.drafter == "llm" else TemplateDrafter()
    report = run_pipeline(repo, symbols, drafter)
    summary = write_output(repo, report, Path(a.out), apply=a.apply)
    print(summary)
    return 0

if __name__ == "__main__":
    sys.exit(main())
