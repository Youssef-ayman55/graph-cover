"""CMSA started from area-oriented Yosys's netlist, against Yosys and the greedy cover,
on benchmark circuits (ISCAS'85 and EPFL, experiments/benchmarks/).

For each circuit:
    yosys (area)    Yosys's `abc` script for a cell library mapped for area
                    (yosys_abc.YOSYS_AREA, &nf -R 1000): the netlist the searches start
                    from, and the base of every ratio
    yosys (default) Yosys's default script (yosys_abc.YOSYS: the best delay, area
                    recovered under it); a reference only, nothing starts from it
    start           the area-oriented netlist as a cover of the graph rebuilt from it
                    (aig_io.dag_from_netlist, DagProblem.cover_of): where Yosys makes both
                    phases of a node with two gates, the second becomes an INV
    greedy          the greedy cover of the same graph (cheapest match first)
    CMSA (<solvers>)   dag_cover.cmsa with that cover as a start, one run per choice of
                    continuous solvers in --variants ("none": no continuous solver, the
                    incumbents are greedy and the start only); the restricted ILPs of
                    the merge sizes --merges run in parallel worker processes
Every netlist is simulated against the circuit, and its area and delay are recomputed from
pattern_lib (every input at 0).  CMSA's search is area-only: delay is reported, not
optimised.  Times: Yosys = ABC's own time; start / greedy / CMSA = the area-oriented
Yosys's time + building
the problem (cuts, matches, matrix) + solving.

Writes experiments/results/cmsa/: runs.csv (one row per circuit and method, written as
each circuit finishes), summary.md and area.png.

    python experiments/run_cmsa.py
    python experiments/run_cmsa.py --only c432 c880 --sub-time 5
    python experiments/run_cmsa.py --resume
    python experiments/run_cmsa.py --replot
"""

import argparse
import csv
import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import aig_io      # noqa: E402
import dag_cover   # noqa: E402
import yosys_abc   # noqa: E402

OUT = os.path.join(HERE, "results", "cmsa")
CIRCUITS = (["iscas85/" + c + ".bench" for c in (
    "c17", "c432", "c499", "c880", "c1355", "c1908", "c2670", "c3540", "c5315", "c6288",
    "c7552")] + ["epfl/" + c + ".aig" for c in (
        "adder", "arbiter", "bar", "cavlc", "ctrl", "dec", "div", "i2c", "int2float")])
FIELDS = ["circuit", "ands", "graph_ands", "matches", "method", "area", "delay", "ok",
          "seconds", "build_s", "continuous_s", "sub_ilp_wall_s", "sub_ilp_sum_s",
          "incumbent_best", "subs"]
# categorical palette (fixed order) for the chart's series
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]


def log(msg):
    print(msg, file=sys.stderr, flush=True)


DEFAULT, AREA = "yosys (default)", "yosys (area)"
BASE = AREA          # every ratio is against the netlist the searches start from


def yosys_area(src, ref):
    """Yosys's script mapped for area: (gates, outputs in ref's order, ABC seconds)."""
    gates, outs, secs = yosys_abc.map_yosys(src, script=yosys_abc.YOSYS_AREA)
    return gates, [outs[o] for o in ref.output_names], secs


def default_columns(by, circs, m):
    """The area ratio to yosys (default) (geometric mean) and the circuits where m is
    smaller."""
    sel = [c for c in circs if (c, m) in by and (c, DEFAULT) in by]
    if not sel:
        return "", ""
    return (f"{gmean([by[(c, m)]['area'] / by[(c, DEFAULT)]['area'] for c in sel]):.3f}",
            f"{sum(by[(c, m)]['area'] < by[(c, DEFAULT)]['area'] for c in sel)}")


def variant_name(v):
    return f"CMSA ({v})"


def run_circuit(path, args):
    name = os.path.splitext(os.path.basename(path))[0]
    src = os.path.join(HERE, "benchmarks", path)
    with tempfile.TemporaryDirectory() as tmp:
        ref_path = os.path.join(tmp, "ref.aig")
        yosys_abc.prepare(src, ref_path)
        ref = aig_io.read_aiger(ref_path)
    d_gates, d_outs, d_secs = yosys_abc.map_yosys(src)          # a reference only
    d_outs = [d_outs[o] for o in ref.output_names]
    gates, outs, y_secs = yosys_area(src, ref)                  # the start
    dag, cover = aig_io.dag_from_netlist(ref.inputs, ref.output_names, gates, outs)
    prob = dag_cover.DagProblem(dag, extra=cover)
    start = prob.cover_of(cover)
    log(f"{name}: {ref.n_ands()} ANDs, Yosys graph {dag.n_ands()} ANDs, {prob.n_x} matches")
    rows = []

    def add(method, g, o, seconds, **extra):
        ok, area, delay = aig_io.evaluate_netlist(ref, g, o)
        rows.append(dict(circuit=name, ands=ref.n_ands(), graph_ands=dag.n_ands(),
                         matches=prob.n_x, method=method, area=area, delay=delay, ok=int(ok),
                         seconds=round(seconds, 3), **extra))
        log(f"   {method:22s} area {area:8.0f} delay {delay:5d} {'ok' if ok else 'WRONG'} "
            f"{seconds:8.2f} s")

    build = round(prob.build_time, 3)
    add(AREA, gates, outs, y_secs)
    add(DEFAULT, d_gates, d_outs, d_secs)
    add("start", *prob.netlist(start), y_secs + prob.build_time, build_s=build)
    g = dag_cover.greedy(prob)
    add("greedy", *prob.netlist(g["chosen"]), y_secs + prob.build_time + g["extract_time"],
        build_s=build)
    for v in args.variants:
        solvers = () if v == "none" else tuple(v.split("+"))
        r = dag_cover.cmsa(prob, solvers=solvers, start=[start], seeds=tuple(range(args.seeds)),
                           roundings=args.roundings, budget=args.budget,
                           time_limit=args.sub_time, merges=tuple(args.merges),
                           parallel=not args.sequential)
        add(variant_name(v), *prob.netlist(r["chosen"]), y_secs + prob.build_time + r["solve_time"],
            build_s=build, continuous_s=round(r["continuous_s"], 3),
            sub_ilp_wall_s=round(r["sub_ilp_s"], 3),
            sub_ilp_sum_s=round(sum(s["seconds"] for s in r["subs"]), 3),
            incumbent_best=r["incumbent_best"], subs=json.dumps(r["subs"]))
    return rows


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    return int(f) if f.is_integer() else f


def gmean(xs):
    xs = [x for x in xs if x > 0]
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else float("nan")


def write_summary(rows, args):
    methods = list(dict.fromkeys(r["method"] for r in rows))
    circs = list(dict.fromkeys(r["circuit"] for r in rows))
    by = {(r["circuit"], r["method"]): r for r in rows}
    lines = ["# CMSA started from area-oriented Yosys's netlist, against Yosys and greedy", "",
             f"Library: pattern_lib.  Cuts: 5 inputs, at most 24 per node.  CMSA: {args.seeds} "
             f"seeds per continuous solver (LP once), {args.roundings} randomized roundings per "
             f"solution, budget {args.budget} iterations; one restricted ILP per merge size "
             f"{', '.join(map(str, args.merges))} (the m best incumbents), each limited to "
             f"{args.sub_time} s, run {'one after another' if args.sequential else 'in parallel worker processes'}.  "
             "Area and delay recomputed from pattern_lib, every input at 0; every netlist was "
             "simulated against the circuit.  CMSA's search is area-only.  Times in seconds; "
             "start / greedy / CMSA include Yosys's time and building the problem.", "",
             "## Geometric means over the circuits, relative to area-oriented Yosys "
             "(`yosys (area)` = 1)", "",
             "`yosys (area)` is Yosys's `abc` script mapped for area (&nf -R 1000), the "
             "netlist the searches start from; `yosys (default)` is Yosys's default script "
             "(the best delay, area recovered under it), a reference only.  The last two "
             "columns compare each method's area with `yosys (default)`.", "",
             "| method | area | delay | time | smaller area than yosys (area) | circuits | "
             "area / yosys (default) | smaller area than yosys (default) |",
             "|---|---|---|---|---|---|---|---|"]
    for m in methods:
        sel = [c for c in circs if (c, m) in by]
        ratio = lambda k, floor=0.0: gmean([max(by[(c, m)][k], floor) / max(by[(c, BASE)][k], floor)
                                            for c in sel])
        wins = sum(by[(c, m)]["area"] < by[(c, BASE)]["area"] for c in sel)
        a_ratio, a_wins = default_columns(by, circs, m)
        lines.append(f"| {m} | {ratio('area'):.3f} | {ratio('delay'):.3f} | "
                     f"{ratio('seconds', 0.01):.1f} | {wins} | {len(sel)} | {a_ratio} | {a_wins} |")
    lines += ["", "## Per circuit: area (delay) seconds", "",
              "| circuit | ANDs / Yosys graph | " + " | ".join(methods) + " |",
              "|---|---|" + "---|" * len(methods)]
    for c in circs:
        r0 = by[(c, BASE)]
        best = min(by[(c, m)]["area"] for m in methods if (c, m) in by)
        cells = []
        for m in methods:
            r = by.get((c, m))
            if r is None:
                cells.append("")
                continue
            a = f"**{r['area']:.0f}**" if r["area"] == best else f"{r['area']:.0f}"
            cells.append(f"{a} ({r['delay']}) {r['seconds']:.2f}")
        lines.append(f"| {c} | {r0['ands']} / {r0['graph_ands']} | " + " | ".join(cells) + " |")
    lines += ["", "## CMSA: time split and the parallel ILP stage", "",
              "continuous = the construct step; sub-ILP wall = time of the parallel stage; "
              "sub-ILP sum = the restricted ILPs' times added up (what one after another "
              "would take); best merge = the merge size whose restricted ILP gave the result "
              "(- when no restricted ILP beat the best incumbent).", "",
              "| circuit | method | continuous s | sub-ILP wall s | sub-ILP sum s | restricted ILPs: merge m -> area (* proved optimal) |",
              "|---|---|---|---|---|---|"]
    for r in rows:
        if r["method"].startswith("CMSA"):
            subs = json.loads(r["subs"])
            txt = ", ".join(f"{s['merge']} -> {'-' if s['area'] is None else int(s['area'])}"
                            f"{'*' if s['optimal'] else ''}" for s in subs)
            lines.append(f"| {r['circuit']} | {r['method']} | {r['continuous_s']} | "
                         f"{r['sub_ilp_wall_s']} | {r['sub_ilp_sum_s']} | {txt} |")
    with open(os.path.join(OUT, "summary.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


def plot(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    methods = [m for m in dict.fromkeys(r["method"] for r in rows)
               if m not in (DEFAULT, "greedy", AREA)]
    circs = list(dict.fromkeys(r["circuit"] for r in rows))
    by = {(r["circuit"], r["method"]): r for r in rows}
    fig, ax = plt.subplots(figsize=(7.2, 5.4))      # sized for a slide
    n = len(methods)
    for i, m in enumerate(methods[: len(COLORS)]):
        xs, ys = [], []
        for k, c in enumerate(circs):
            if (c, m) in by:
                xs.append(k + (i - (n - 1) / 2) * 0.14)
                ys.append(by[(c, m)]["area"] / by[(c, BASE)]["area"])
        ax.scatter(xs, ys, s=36, color=COLORS[i], label=m, zorder=3,
                   edgecolors="white", linewidths=1)
    ax.axhline(1.0, color="#555555", linewidth=1, linestyle="--", zorder=2)
    ax.set_xticks(range(len(circs)))
    ax.set_xticklabels(circs, rotation=60, ha="right", fontsize=9)
    ax.set_ylabel("area / area-oriented Yosys area")
    ax.set_title("Area relative to area-oriented Yosys (dashed line = the start; lower "
                 "is better)", loc="left", fontsize=10)
    ax.grid(axis="y", color="#e5e5e5", linewidth=0.8, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, ncol=3, fontsize=8.5, loc="upper center",
              bbox_to_anchor=(0.5, -0.3), columnspacing=1.2, handletextpad=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "area.png"), dpi=200, bbox_inches="tight",
                pad_inches=0.03)
    plt.close(fig)


def run(args):
    if not args.replot and not yosys_abc.available():
        raise SystemExit("yosys-abc not found; this experiment needs Yosys's ABC")
    os.makedirs(OUT, exist_ok=True)
    csv_path = os.path.join(OUT, "runs.csv")
    rows, done = [], set()
    if args.replot:
        with open(csv_path) as f:
            rows = [{k: _num(v) for k, v in r.items()} for r in csv.DictReader(f)]
        write_summary(rows, args)
        plot(rows)
        log(f"wrote {OUT}")
        return 0
    if args.resume and os.path.exists(csv_path):
        with open(csv_path) as f:
            rows = [{k: _num(v) for k, v in r.items()} for r in csv.DictReader(f)]
        done = {r["circuit"] for r in rows}
    else:
        with open(csv_path, "w", newline="") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writeheader()
    for path in CIRCUITS:
        name = os.path.splitext(os.path.basename(path))[0]
        if (args.only and name not in args.only) or name in done:
            continue
        new = run_circuit(path, args)
        with open(csv_path, "a", newline="") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writerows(new)
        rows += [{k: _num(v) for k, v in r.items()} for r in new]
    if args.only:
        rows = [r for r in rows if r["circuit"] in args.only]
    write_summary(rows, args)
    plot(rows)
    bad = [r for r in rows if r["ok"] != 1]
    for r in bad:
        log(f"WRONG FUNCTION: {r['circuit']} {r['method']}")
    log(f"wrote {OUT}")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", nargs="*", help="circuit names (default: all 20)")
    ap.add_argument("--variants", nargs="+", default=["none", "adam", "lbfgsb", "lp"],
                    help="continuous solvers of CMSA's construct step, one run each: none, "
                         "adam, lbfgsb, lp, or several joined by + (e.g. adam+lbfgsb)")
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--roundings", type=int, default=10)
    ap.add_argument("--budget", type=int, default=2000)
    ap.add_argument("--sub-time", type=float, default=10.0, help="limit of each restricted ILP")
    ap.add_argument("--merges", type=int, nargs="+", default=[3, 5, 8, 13],
                    help="merge sizes, one restricted ILP each")
    ap.add_argument("--sequential", action="store_true",
                    help="run the restricted ILPs one after another instead of in parallel")
    ap.add_argument("--resume", action="store_true",
                    help="keep the circuits already in runs.csv and run the rest")
    ap.add_argument("--replot", action="store_true",
                    help="rebuild summary.md and area.png from runs.csv")
    ap.add_argument("--out", help="output folder (default: OUT)")
    args = ap.parse_args(argv)
    global OUT
    OUT = args.out or OUT
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
