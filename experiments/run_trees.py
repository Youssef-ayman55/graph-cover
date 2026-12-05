"""The two alternatives against the DP on trees: the public cases and generated trees of
growing size (the inputs of the main solution, as the handout's alternatives study asks).

For each tree:
    DP              dp_cover.area_cover, the main solution (run.py map): the minimum-area
                    cover under the handout's rules (patterns matched by shape, AND2
                    inputs in either order, XOR2 / XNOR2 only on primary inputs); its time
                    alone (median of 5 runs), and `python run.py map FILE` end to end (a
                    fresh process)
    greedy          dag_cover.greedy: from the root down, the cheapest match at each
                    needed node
    LP relaxation   dag_cover.lp, the LP relaxation's solution followed from the root
    SA (1 s), SA (10 s)   sa.anneal from the greedy cover
    CMSA (lp)       dag_cover.cmsa with no start (its incumbents: the greedy cover and
                    roundings of the LP relaxation, the cheapest continuous solver on the
                    benchmark circuits)

The matches greedy, LP, SA and CMSA choose from (--matching):
    patterns (default)  the DP's own: tree_problem.TreeProblem, every way
                    pattern_lib.match (unchanged) fits each pattern at each node of the
                    tree as given.  The same problem as the DP, so the DP's area is the
                    optimum and the others can at best equal it.
    cuts            dag_cover.DagProblem on the tree as an AIG (dag_from_tree): 5-input
                    cuts matched by function in both phases, where an INV of an INV
                    disappears (complemented edges).  A larger set of covers than the
                    DP's, so they can come in below the DP's area.  Written to
                    results/trees_cuts/.
Every netlist is simulated against the tree; area and delay come from pattern_lib, with
every input arriving at 0.

Trees: the public cases (--public DIR, the handout's tests/cover/visible/), and random
read-once trees from gen_trees.py of --sizes nodes, --seeds each, in two shapes, deep
(depth about n/2) and balanced (depth about log n).  Read-once: every leaf has primary
inputs of its own.  With inputs shared between leaves, a random tree often computes a
constant (a signal and its complement meet in one AND cone): in a trial, 2 to 5 of 10
trees of 50 to 1000 nodes gave one value on 4096 random input vectors, and a constant
function says nothing about covering.

Writes experiments/results/trees/ (--matching cuts: results/trees_cuts/): runs.csv,
summary.md, area.png and time.png.

    python experiments/run_trees.py --public ../option5_cover/tests/cover/visible
    python experiments/run_trees.py --sizes 50 100 --seeds 1
    python experiments/run_trees.py --public ... --matching cuts
"""

import argparse
import csv
import glob
import os
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import aig_io      # noqa: E402
import dag_cover   # noqa: E402
import dp_cover    # noqa: E402
import gen_trees   # noqa: E402
import pattern_lib  # noqa: E402
import sa          # noqa: E402
import subject     # noqa: E402
import tree_problem  # noqa: E402
from run_cmsa import COLORS, _num, log   # noqa: E402

OUT = os.path.join(HERE, "results", "trees")              # set by run() from --matching
FIELDS = ["family", "tree", "nodes", "inputs", "method", "area", "delay", "ok", "seconds"]
FAMILIES = {"deep": "deep", "balanced": "balanced"}       # family -> gen_trees shape
METHODS = ["DP", "DP (run.py map)", "greedy", "LP relaxation", "SA (1 s)", "SA (10 s)",
           "CMSA (lp)"]                                              # row order
CHART = ["greedy", "SA (1 s)", "SA (10 s)", "CMSA (lp)"]            # area chart series
TIME_CHART = ["DP", "DP (run.py map)", "SA (1 s)", "CMSA (lp)"]
COLOR = {"SA (1 s)": COLORS[1], "SA (10 s)": COLORS[2],
         "CMSA (lp)": COLORS[3], "greedy": COLORS[4], "DP": "#555555",
         "DP (run.py map)": "#555555"}                               # one per method
DASHED = {"DP (run.py map)"}


def dag_from_tree(tree):
    """The tree as a one-output aig_io.Dag (the reference the netlists are simulated
    against)."""
    dag = aig_io.Dag(tree.inputs, [tree.root])
    lit = {x: 2 * (i + 1) for i, x in enumerate(tree.inputs)}
    for name in tree.postorder():
        kind, kids = tree.nodes[name]
        if kind == pattern_lib.INV:
            lit[name] = lit[kids[0]] ^ 1
        else:
            lit[name] = dag.add_and(lit[kids[0]], lit[kids[1]])
    dag.outputs = [lit[tree.root]]
    return dag.finish()


def dp_netlist(cover):
    """The DP's cover (a SubjectTree of gates) as (gates, outputs) for evaluate_netlist."""
    gates = []
    for name in cover.postorder():
        gate, ins = cover.nodes[name]
        gates.append((gate, name, list(ins)))
    return gates, [cover.root]


def _row(family, label, tree, ref, method, gates, outs, seconds):
    """One row: the netlist simulated against the tree, area and delay from pattern_lib."""
    ok, area, delay = aig_io.evaluate_netlist(ref, gates, outs)
    return dict(family=family, tree=label, nodes=len(tree.nodes), inputs=len(tree.inputs),
                method=method, area=area, delay=delay, ok=int(ok), seconds=round(seconds, 4))


def _alternatives(task):
    """greedy, LP, SA and CMSA on one tree: the DP's matches on the tree, or cut matches
    on its AIG."""
    family, label, text, matching, sub_time = task
    tree = subject.parse_text(text)
    ref = dag_from_tree(tree)
    rows = []

    def add(method, gates, outs, seconds):
        rows.append(_row(family, label, tree, ref, method, gates, outs, seconds))

    prob = tree_problem.TreeProblem(tree) if matching == "patterns" else dag_cover.DagProblem(ref)
    g = dag_cover.greedy(prob)
    base = prob.build_time + g["extract_time"]
    add("greedy", *prob.netlist(g["chosen"]), base)
    r = dag_cover.lp(prob)
    add("LP relaxation", *prob.netlist(r["chosen"]), prob.build_time + r["solve_time"]
        + r["extract_time"])
    for t in (1.0, 10.0):
        r = sa.anneal(prob, g["chosen"], time_limit=t, seed=0)
        add(f"SA ({t:g} s)", *prob.netlist(r["chosen"]), base + r["solve_time"])
    r = dag_cover.cmsa(prob, solvers=("lp",), time_limit=sub_time)
    add("CMSA (lp)", *prob.netlist(r["chosen"]), prob.build_time + r["solve_time"])
    return rows


def dp_rows(family, label, text):
    """The DP: dp_cover.area_cover alone, the median time of 5 runs."""
    tree = subject.parse_text(text)
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        area, cover, _ = dp_cover.area_cover(tree)
        times.append(time.perf_counter() - t0)
    row = _row(family, label, tree, dag_from_tree(tree), "DP", *dp_netlist(cover),
               statistics.median(times))
    if row["area"] != area:
        raise SystemExit(f"{label}: DP cover area {row['area']} != {area}")
    return row


def map_row(dp_row, path):
    """`python run.py map FILE` end to end in a fresh process; it must print the DP's area."""
    t0 = time.perf_counter()
    p = subprocess.run([sys.executable, os.path.join(ROOT, "run.py"), "map", path],
                       capture_output=True, text=True, cwd=ROOT)
    secs = time.perf_counter() - t0
    if p.returncode != 0 or not p.stdout.startswith(f"AREA {dp_row['area']}\n"):
        raise SystemExit(f"{dp_row['tree']}: run.py map did not print AREA {dp_row['area']}")
    return dict(dp_row, method="DP (run.py map)", seconds=round(secs, 4))


def trees(args):
    if args.public:
        for path in sorted(glob.glob(os.path.join(args.public, "*.txt"))):
            with open(path) as f:
                yield "public", os.path.basename(path), path, f.read()
    tmp = tempfile.mkdtemp()
    for family, shape in FAMILIES.items():
        for n in args.sizes:
            for seed in range(args.seeds):
                text = gen_trees.random_tree(n, 0, seed, shape=shape, read_once=True)
                path = os.path.join(tmp, f"{family}_{n}_{seed}.txt")
                with open(path, "w") as f:
                    f.write(text)
                yield family, f"{n}/{seed}", path, text


MATCHING = {
    "patterns": "greedy, LP relaxation, SA and CMSA choose from the DP's own matches (every "
                "way pattern_lib.match fits each pattern at each node of the tree as given), "
                "so they solve the DP's problem: the DP's area is the optimum and they can at "
                "best equal it (100%).",
    "cuts": "greedy, LP relaxation, SA and CMSA cover the tree as an AIG (no logic "
            "optimisation) but match 5-input cuts by function in both phases and drop "
            "INV pairs (complemented edges), a larger set of covers than the DP's, so they "
            "can go below the DP's area (below 100%).",
}


def write_summary(rows, args):
    by = {}
    for r in rows:
        by.setdefault((r["family"], r["tree"]), {})[r["method"]] = r
    methods = list(dict.fromkeys(r["method"] for r in rows))
    lines = ["# The alternatives against the DP on trees", "",
             "DP = dp_cover.area_cover (run.py map), the minimum area under the handout's "
             "matching rules.  " + MATCHING[args.matching] + "  SA: from "
             "the greedy cover, one seed; CMSA: no start, LP relaxation, 3, 5, 8 "
             f"and 13 merged incumbents, restricted ILPs of {args.sub_time:g} s in parallel.  "
             "Area and delay recomputed from pattern_lib, every input at 0; every netlist "
             "was simulated against the tree.  Times in seconds; DP: the median of 5 runs of "
             "area_cover alone.  All times are at the clock speed this laptop holds under "
             "sustained load (a short burst on an idle machine runs up to about 3.5 times "
             "faster); 'DP (run.py map)' is the "
             "whole program in a fresh process; greedy, LP, SA and CMSA include building "
             "the problem (the matches).", ""]
    pub = [k for k in by if k[0] == "public"]
    if pub:
        lines += ["## Public cases: area (delay) seconds", "",
                  "| tree | nodes | " + " | ".join(methods) + " |", "|---|---|" + "---|" * len(methods)]
        for k in pub:
            m = by[k]
            lines.append(f"| {k[1]} | {m['DP']['nodes']} | " + " | ".join(
                f"{m[x]['area']} ({m[x]['delay']}) {m[x]['seconds']:.3f}" for x in methods) + " |")
        lines.append("")
    for fam in FAMILIES:
        keys = [k for k in by if k[0] == fam]
        if not keys:
            continue
        sizes = sorted({by[k]["DP"]["nodes"] // 1 for k in keys})
        groups = {}
        for k in keys:
            groups.setdefault(int(k[1].split("/")[0]), []).append(by[k])
        lines += [f"## Generated trees, {fam}: median area as % of the DP, and median seconds", "",
                  f"{args.seeds} read-once trees per size (sizes are the asked node counts, "
                  "the trees come out a few nodes larger).", "",
                  "| size | " + " | ".join(methods) + " |", "|---|" + "---|" * len(methods)]
        for n in sorted(groups):
            g = groups[n]
            cells = []
            for x in methods:
                pct = statistics.median(100.0 * t[x]["area"] / t["DP"]["area"] for t in g)
                sec = statistics.median(t[x]["seconds"] for t in g)
                cells.append(f"{pct:.1f}% {sec:.3f}s")
            lines.append(f"| {n} | " + " | ".join(cells) + " |")
        lines.append("")
    with open(os.path.join(OUT, "summary.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


def plot(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fams = [f for f in FAMILIES if any(r["family"] == f for r in rows)]
    if not fams:
        return
    by = {}
    for r in rows:
        if r["family"] in fams:
            by.setdefault((r["family"], int(r["tree"].split("/")[0])), {}).setdefault(
                r["method"], []).append(r)

    def series(fam, method, value):
        xs, ys = [], []
        for (f, n), m in sorted(by.items()):
            if f == fam and method in m:
                xs.append(n)
                ys.append(statistics.median(value(r, m) for r in m[method]))
        return xs, ys

    for name, methods, value, ylabel, logy in (
            ("area.png", CHART,
             lambda r, m: 100.0 * r["area"] / next(d["area"] for d in m["DP"] if d["tree"] == r["tree"]),
             "area as % of the DP's (median)", False),
            ("time.png", TIME_CHART, lambda r, m: max(r["seconds"], 1e-4), "seconds (median)", True)):
        fig, axes = plt.subplots(1, len(fams), figsize=(5.5 * len(fams), 4.2), sharey=not logy)
        axes = [axes] if len(fams) == 1 else list(axes)
        for ax, fam in zip(axes, fams):
            for mth in methods:
                xs, ys = series(fam, mth, value)
                ax.plot(xs, ys, marker="o", markersize=5, linewidth=2, color=COLOR[mth], label=mth,
                        linestyle="--" if mth in DASHED else "-")
            if name == "area.png":
                ax.axhline(100, color="#555555", linestyle="--", linewidth=1)
            ax.set_xscale("log")
            if logy:
                ax.set_yscale("log")
            ax.set_title(fam, loc="left", fontsize=11)
            ax.set_xlabel("tree size (nodes)")
            ax.grid(color="#e5e5e5", linewidth=0.8)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
        axes[0].set_ylabel(ylabel)
        handles, labels = axes[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="lower center", ncol=len(labels), frameon=False,
                   fontsize=9)
        title = ("Area against the DP (dashed line = DP; lower is smaller)" if name == "area.png"
                 else "Run time against tree size")
        fig.suptitle(title, x=0.01, ha="left", fontsize=12)
        fig.tight_layout(rect=(0, 0.07, 1, 1))
        fig.savefig(os.path.join(OUT, name), dpi=150)
        plt.close(fig)


def replot(args):
    """Summary and charts again from runs.csv, without running anything."""
    with open(os.path.join(OUT, "runs.csv")) as f:
        rows = [{k: (v if k in ("family", "tree", "method") else _num(v)) for k, v in r.items()}
                for r in csv.DictReader(f)]
    write_summary(rows, args)
    plot(rows)
    log(f"wrote {OUT}")
    return 0 if all(r["ok"] == 1 for r in rows) else 1


def run(args):
    global OUT
    OUT = args.out or os.path.join(HERE, "results",
                                   "trees" if args.matching == "patterns" else "trees_cuts")
    if args.replot:
        return replot(args)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "runs.csv")
    with open(path, "w", newline="") as f:
        csv.DictWriter(f, fieldnames=FIELDS).writeheader()

    def append(new):
        with open(path, "a", newline="") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writerows(new)

    # Passes from the lightest to the heaviest: the DP on every tree, run.py map, greedy /
    # LP / SA / CMSA.  The clock of this laptop drops within seconds of sustained
    # load (the DP on a 2000-node tree: 21.5 ms in a short burst on an idle machine,
    # 77-84 ms after 15 s of load), so all times here are at the sustained clock speed.
    items = list(trees(args))
    rows = []
    dps = [dp_rows(family, label, text) for family, label, _, text in items]
    append(dps)
    rows += dps
    maps = [map_row(d, tree_path) for d, (_, _, tree_path, _) in zip(dps, items)]
    append(maps)
    rows += maps
    for family, label, _, text in items:
        new = _alternatives((family, label, text, args.matching, args.sub_time))
        log(f"{family:11s} {label:16s} " + " ".join(f"{x['method']}={x['area']}" for x in new))
        append(new)
        rows += new
    order = {m: i for i, m in enumerate(METHODS)}
    pos = {(f, lb): i for i, (f, lb, _, _) in enumerate(items)}
    rows.sort(key=lambda r: (pos[(r["family"], r["tree"])], order[r["method"]]))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    rows = [{k: _num(v) for k, v in r.items()} for r in rows]
    rows = [{**r, "tree": str(r["tree"])} for r in rows]
    write_summary(rows, args)
    plot(rows)
    bad = [r for r in rows if r["ok"] != 1]
    for r in bad:
        log(f"WRONG FUNCTION: {r['family']} {r['tree']} {r['method']}")
    log(f"wrote {OUT}")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--public", help="folder of the public cases (the handout's tests/cover/visible)")
    ap.add_argument("--sizes", type=int, nargs="*", default=[50, 100, 200, 500, 1000, 2000])
    ap.add_argument("--seeds", type=int, default=3, help="trees per size and family")
    ap.add_argument("--sub-time", type=float, default=10.0, help="CMSA's restricted-ILP limit")
    ap.add_argument("--matching", choices=["patterns", "cuts"], default="patterns",
                    help="the matches of greedy, LP, SA and CMSA: the DP's patterns, or cuts")
    ap.add_argument("--out", help="output folder (default: results/trees or results/trees_cuts)")
    ap.add_argument("--replot", action="store_true",
                    help="only rewrite summary.md and the charts from runs.csv")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
