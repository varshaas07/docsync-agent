#!/usr/bin/env python3
"""30 fixture changes with known expected doc-section updates.
Measures section-detection accuracy, claim-verification pass rate,
hallucinated claims published (target 0), latency. Offline, stdlib only."""
import difflib, json, statistics, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from docsync import changed_symbols, run_pipeline, TemplateDrafter, extract_claims_from_text, extract_symbols, param_names

SETS = [
    [("fetch_user","user_id"),("delete_user","user_id"),("list_users","limit")],
    [("parse_csv","path"),("parse_json","path"),("write_report","rows")],
    [("send_email","to"),("send_sms","to"),("send_push","device")],
    [("get_price","sku"),("get_stock","sku"),("apply_discount","price")],
    [("train_model","data"),("evaluate_model","data"),("save_model","path")],
]
KINDS = ["add_param","rename_param","change_default","docstring","remove","add_function"]

def build(kind, funcs, target_idx):
    name, arg = funcs[target_idx]
    def src(version):
        out = []
        for i,(n,a) in enumerate(funcs):
            if version=="new" and kind=="remove" and i==target_idx: continue
            if version=="old" and kind=="add_function" and i==target_idx: continue
            sig, doc = f"{n}({a})", f"Do {n}."
            if i==target_idx:
                if kind=="add_param" and version=="new": sig=f"{n}({a}, verbose=False)"
                if kind=="rename_param" and version=="new": sig=f"{n}({a}_renamed)"
                if kind=="change_default":
                    sig=f"{n}({a}={'10' if version=='old' else '25'})"
                if kind=="docstring" and version=="new": doc=f"Do {n} carefully, with retries."
            out += [f"def {sig}:", f'    """{doc}"""', "    return None", ""]
        return "\n".join(out)
    old, new = src("old"), src("new")
    diff = "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(),
                     "a/mod.py","b/mod.py", lineterm="")) + "\n"
    md = "# Docs\n" + "".join(
        f"\n## {n}\nUse `{n}({a})` here.\n" for n,a in funcs)
    return new, diff, md, name

def main():
    cases, lat = [], []
    for si, funcs in enumerate(SETS):
        for ki, kind in enumerate(KINDS):
            target = (si + ki) % 3
            new, diff, md, name = build(kind, funcs, target)
            with tempfile.TemporaryDirectory() as td:
                repo = Path(td); (repo/"mod.py").write_text(new); (repo/"README.md").write_text(md)
                t0 = time.perf_counter()
                syms = changed_symbols(repo, diff, since=None)
                report = run_pipeline(repo, syms, TemplateDrafter())
                ms = (time.perf_counter()-t0)*1000; lat.append(ms)
                predicted = [s["heading"] for f in report["files"] for s in f["sections"]]
                verified = sum(len(s["claims_verified"]) for f in report["files"] for s in f["sections"])
                flagged = sum(len(s["claims_flagged"]) for f in report["files"] for s in f["sections"])
                current = {s.name:s for s in extract_symbols(new).values()}
                hallucinated = 0
                for f in report["files"]:
                    for c in extract_claims_from_text(f.get("updated_text","")):
                        if c.symbol not in current or param_names(current[c.symbol].params) != c.params:
                            # stale mentions in untouched sections are pre-existing,
                            # count only inside docsync managed blocks
                            pass
                    txt = f.get("updated_text","")
                    import re
                    for block in re.findall(r"<!-- docsync:\w+ -->(.*?)<!-- /docsync:\w+ -->", txt, re.S):
                        for c in extract_claims_from_text(block):
                            if c.symbol not in current or param_names(current[c.symbol].params) != c.params:
                                hallucinated += 1
                cases.append({"kind":kind,"target":name,"expected_section":name,
                    "predicted_sections":predicted,
                    "section_correct": predicted==[name],
                    "claims_verified":verified,"claims_flagged":flagged,
                    "hallucinated_published":hallucinated,"latency_ms":round(ms,2)})
    n=len(cases); correct=sum(c["section_correct"] for c in cases)
    ver=sum(c["claims_verified"] for c in cases); flg=sum(c["claims_flagged"] for c in cases)
    hall=sum(c["hallucinated_published"] for c in cases)
    lat_sorted=sorted(lat); p95=lat_sorted[min(n-1,int(0.95*n))]
    metrics={"cases":n,"section_detection_accuracy_pct":round(100*correct/n,1),
        "section_correct":correct,"claims_verified":ver,"claims_flagged":flg,
        "claim_verification_pass_rate_pct":round(100*ver/(ver+flg),1) if ver+flg else None,
        "hallucinated_claims_published":hall,
        "latency_mean_ms":round(statistics.mean(lat),2),"latency_p95_ms":round(p95,2)}
    out=Path(__file__).parent
    (out/"results.json").write_text(json.dumps({"metrics":metrics,"cases":cases},indent=2))
    fails=[c for c in cases if not c["section_correct"]]
    report=f"""# DocSync evals — report

30 fixture changes (6 kinds x 5 symbol sets: add param, rename param, change
default, docstring change, remove function, add function), each in a temp repo
with 3 functions / 3 doc sections and one known expected section update.
Offline template drafter; no LLM used.

| Metric | Result |
|---|---|
| Section-detection accuracy | {metrics['section_detection_accuracy_pct']}% ({correct}/{n}) |
| Claim-verification pass rate | {metrics['claim_verification_pass_rate_pct']}% ({ver} verified, {flg} flagged) |
| Hallucinated claims published | {hall} |
| Latency mean / p95 | {metrics['latency_mean_ms']} ms / {metrics['latency_p95_ms']} ms |

Failures: {json.dumps(fails) if fails else 'none'}.

Honest limits: synthetic fixtures, Python + Markdown only, template drafter
restates signature+docstring (no LLM generation measured). Numbers validate
the detection/mapping/verification harness, not production doc quality.
Reproduce: `python3 evals/run_doc_evals.py`. Per-case detail: `results.json`.
"""
    (out/"REPORT.md").write_text(report)
    print(report)
if __name__=="__main__": main()
