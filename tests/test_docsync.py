import sys, tempfile, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from docsync import (extract_symbols, parse_diff, changed_symbols, split_sections,
                     mentions, verify_claims, extract_claims_from_text, Claim,
                     run_pipeline, TemplateDrafter)
FIX = Path(__file__).parent / "fixtures"
passed = failed = 0
def check(name, cond):
    global passed, failed
    print(("PASS " if cond else "FAIL ") + name)
    passed, failed = passed + bool(cond), failed + (not cond)

syms = extract_symbols((FIX/"repo/calc.py").read_text(), "calc.py")
check("AST extracts functions+class", {"add","subtract","Calculator"} <= set(syms))
check("signature with default", syms["add"].signature == "add(a, b, rounding=None)")
check("class params drop self", syms["Calculator"].params == ["precision=2"])
check("diff parsed", "calc.py" in parse_diff((FIX/"change.diff").read_text()))

changed = changed_symbols(FIX/"repo", (FIX/"change.diff").read_text(), since=None)
check("changed symbol detected = add only", [s.name for s in changed] == ["add"])

secs = split_sections((FIX/"repo/README.md").read_text())
check("section mapping by symbol mention",
      [s.heading for s in secs if mentions(s.text, "add")] == ["Adding"])
check("word-boundary: add not in Subtracting section",
      not mentions([s for s in secs if s.heading=="Subtracting"][0].text, "add"))

report = run_pipeline(FIX/"repo", changed, TemplateDrafter())
upd = report["files"][0]["updated_text"]
check("stale signature replaced", "`add(a, b, rounding=None)`" in upd and "`add(a, b)`" not in upd)
check("unrelated section untouched",
      "## Subtracting\nUse `subtract(a, b)` to subtract." in upd)
check("claims verified, none flagged",
      report["files"][0]["sections"][0]["claims_flagged"] == [])

current = {s.name: s for s in syms.values()}
ok, bad = verify_claims([Claim("add", ["a","b","rounding"]),
                         Claim("add", ["a","b"]),               # stale params
                         Claim("multiply", ["a","b"])],          # hallucinated
                        current, set())
check("verification: 1 ok, stale+hallucinated flagged", len(ok)==1 and len(bad)==2)
check("claims extracted from drafted text",
      extract_claims_from_text("use `add(a, b)` now")[0].params == ["a","b"])

# removed symbol: flagged section note, claim verified as removal
from docsync import Symbol
tmp = Path(tempfile.mkdtemp()); shutil.copytree(FIX/"repo", tmp, dirs_exist_ok=True)
(tmp/"calc.py").write_text((tmp/"calc.py").read_text().split("def subtract")[0])
rep2 = run_pipeline(tmp, [Symbol("subtract","subtract","function",["a","b"],
                    "subtract(a, b)",file="calc.py",change="removed")], TemplateDrafter())
check("removed symbol produces stale warning",
      "was removed" in rep2["files"][0]["updated_text"])

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
