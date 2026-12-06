"""Run the submitted run.py on the instructor's hidden cover cases (support script).

For every hidden case of option "cover" in the instructor's tests/manifest.json, runs
`python run.py <map|delay> <input>` (the command the manifest gives), then
`python run.py draw <input> <output>`, and writes into this folder:

    <case>.txt       the hidden input (copied unchanged)
    <case>.out       run.py's output
    <case>.svg       run.py draw's picture of that output
    <case>.expected  the reference output (copied unchanged)
    summary.md       per case: command, our AREA/DELAY against the reference, exact match
    index.html       the same table with every picture, for showing in a browser
    grade.txt        the official grade.py on the full test set (with --grader)

Only run.py is used to produce the results; nothing in it is changed.  A case passes when
the output matches the reference exactly, with trailing spaces and blank lines at the end
ignored (the handout's rule).

    python hidden_tests/run_hidden.py --tests <instructor's tests folder>
        [--grader <handout folder>/grade.py]
"""

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def run_py(*args):
    t0 = time.perf_counter()
    p = subprocess.run([sys.executable, os.path.join(ROOT, "run.py"), *args],
                       capture_output=True, text=True, cwd=ROOT, timeout=120)
    secs = time.perf_counter() - t0
    if p.returncode != 0:
        raise SystemExit(f"run.py {' '.join(args)} failed (exit {p.returncode}):\n{p.stderr}")
    return p.stdout, secs


def normal(text):
    """The handout's comparison: trailing spaces and trailing blank lines ignored."""
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def numbers(text):
    vals = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] in ("AREA", "DELAY"):
            vals[parts[0]] = parts[1]
    return vals


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tests", required=True, help="the instructor's tests folder (has manifest.json)")
    ap.add_argument("--grader", help="the handout's grade.py, to also run the official grader")
    args = ap.parse_args(argv)
    tests = os.path.abspath(args.tests)
    man = json.load(open(os.path.join(tests, "manifest.json")))
    cases = [c for part in ("core", "full") for c in man["cover"][part]
             if c["hidden"] and c["check"] == "exact"]
    if not cases:
        raise SystemExit("no hidden cover cases in the manifest")

    rows = []
    for c in cases:
        name = c["id"]
        src = os.path.join(tests, "cover", c["input"])
        inp = os.path.join(HERE, f"{name}.txt")
        shutil.copyfile(src, inp)
        shutil.copyfile(os.path.join(tests, "cover", c["expected"]),
                        os.path.join(HERE, f"{name}.expected"))
        rel = os.path.relpath(inp, ROOT)
        out, secs = run_py(c["cmd"], rel)
        out_path = os.path.join(HERE, f"{name}.out")
        with open(out_path, "w", newline="\n") as f:
            f.write(out)
        svg, _ = run_py("draw", rel, os.path.relpath(out_path, ROOT))
        with open(os.path.join(HERE, f"{name}.svg"), "w", newline="\n") as f:
            f.write(svg)
        exp = open(os.path.join(HERE, f"{name}.expected")).read()
        ours, ref = numbers(out), numbers(exp)
        nodes = sum(1 for line in open(inp) if line.split()[:1] == [".node"])
        rows.append(dict(case=name, cmd=c["cmd"], nodes=nodes, secs=secs, ours=ours, ref=ref,
                         ok=normal(out) == normal(exp)))
        print(f"{name:<8} run.py {c['cmd']:<5} {'PASS' if rows[-1]['ok'] else 'FAIL'}  "
              f"ours {ours}  reference {ref}  ({secs:.2f} s)")

    def num(d, k):
        return d.get(k, "-")

    head = ("| case | nodes | command | our AREA | reference AREA | our DELAY | "
            "reference DELAY | exact match | run.py time (s) |")
    lines = ["# Hidden cover cases: run.py against the reference", "",
             "Every result here was written by `python hidden_tests/run_hidden.py` with the "
             "submitted `run.py` (no other code).  Exact match = the output equals the "
             "reference line for line (trailing spaces and blank lines at the end ignored).",
             "", head, "|" + "---|" * 9]
    for r in rows:
        lines.append(f"| {r['case']} | {r['nodes']} | `run.py {r['cmd']}` | {num(r['ours'], 'AREA')} | "
                     f"{num(r['ref'], 'AREA')} | {num(r['ours'], 'DELAY')} | {num(r['ref'], 'DELAY')} | "
                     f"{'PASS' if r['ok'] else 'FAIL'} | {r['secs']:.2f} |")
    passed = sum(r["ok"] for r in rows)
    lines += ["", f"{passed} of {len(rows)} hidden cases match the reference exactly.", "",
              "Pictures: `<case>.svg` (`run.py draw` of each output); outputs: `<case>.out`; "
              "references: `<case>.expected`."]

    if args.grader:
        g = subprocess.run([sys.executable, os.path.abspath(args.grader), "cover", "--sub", ".",
                            "--tests", tests], capture_output=True, text=True, cwd=ROOT)
        with open(os.path.join(HERE, "grade.txt"), "w", newline="\n") as f:
            f.write(g.stdout + g.stderr)
        tail = [line for line in g.stdout.splitlines() if line.strip()][-3:]
        lines += ["", "Official grader (`grade.py cover --sub . --tests <the full test set>`, "
                  "hidden cases included), last lines; the full report is `grade.txt`:", "",
                  "```"] + tail + ["```"]
        print("\n".join(tail))

    with open(os.path.join(HERE, "summary.md"), "w", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    with open(os.path.join(HERE, "index.html"), "w", newline="\n") as f:
        f.write("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Hidden cover cases"
                "</title><style>body{font-family:sans-serif;margin:24px}table{border-collapse:"
                "collapse}td,th{border-bottom:1px solid #ddd;padding:4px 10px;text-align:left}"
                ".pass{color:#0a7d3b;font-weight:bold}.fail{color:#c0392b;font-weight:bold}"
                "section{margin:28px 0}img{max-width:100%;max-height:85vh}pre{background:#f6f6f6;"
                "padding:8px;display:inline-block;vertical-align:top;margin-right:24px}</style>"
                "</head><body><h1>Hidden cover cases: run.py against the reference</h1><table>"
                "<tr><th>case</th><th>nodes</th><th>command</th><th>our AREA</th>"
                "<th>reference AREA</th><th>our DELAY</th><th>reference DELAY</th>"
                "<th>exact match</th></tr>")
        for r in rows:
            cls = "pass" if r["ok"] else "fail"
            f.write(f"<tr><td><a href='#{r['case']}'>{r['case']}</a></td><td>{r['nodes']}</td>"
                    f"<td>run.py {r['cmd']}</td><td>{num(r['ours'], 'AREA')}</td>"
                    f"<td>{num(r['ref'], 'AREA')}</td><td>{num(r['ours'], 'DELAY')}</td>"
                    f"<td>{num(r['ref'], 'DELAY')}</td><td class='{cls}'>"
                    f"{'PASS' if r['ok'] else 'FAIL'}</td></tr>")
        f.write(f"</table><p>{passed} of {len(rows)} hidden cases match the reference "
                "exactly.</p>")
        for r in rows:
            out = open(os.path.join(HERE, f"{r['case']}.out")).read()
            exp = open(os.path.join(HERE, f"{r['case']}.expected")).read()
            f.write(f"<section id='{r['case']}'><h2>{r['case']} (run.py {r['cmd']})</h2>"
                    f"<pre><b>run.py output</b>\n{html.escape(out)}</pre>"
                    f"<pre><b>reference</b>\n{html.escape(exp)}</pre>"
                    f"<div><img src='{r['case']}.svg' alt='run.py draw: {r['case']}'></div>"
                    "</section>")
        f.write("</body></html>\n")
    print(f"wrote {os.path.relpath(HERE, ROOT)}/ ({passed}/{len(rows)} exact)")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
