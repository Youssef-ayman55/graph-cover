"""Simulated annealing started from area-oriented Yosys's netlist, against Yosys and the
greedy cover, on the same 20 benchmark circuits as run_cmsa.py.

For each circuit:
    yosys (area)    Yosys's `abc` script for a cell library mapped for area
                    (yosys_abc.YOSYS_AREA, &nf -R 1000): the netlist the searches start
                    from, and the base of every ratio
    yosys (default) Yosys's default script (yosys_abc.YOSYS: the best delay, area
                    recovered under it); a reference only, nothing starts from it
    start           the area-oriented netlist as a cover of the graph rebuilt from it (as in
                    run_cmsa.py)
    greedy          the greedy cover of the same graph
    SA (<t> s)      sa.anneal from the start with a time budget of t seconds, for each t
                    in --times (one seed)
    SA 4x ...       sa.parallel_anneal: --chains chains of --chain-time seconds each, in
                    parallel worker processes, the best kept; "Yosys + 3 random": one
                    chain from the start and the others from random covers; "4x Yosys":
                    every chain from the start, with different seeds
Every netlist is simulated against the circuit, and its area and delay are recomputed
from pattern_lib (every input at 0).  SA is area-only: delay is reported, not optimised.
Times: Yosys = ABC's own time; start / greedy / SA = the area-oriented Yosys's time +
building the problem + annealing.

Writes experiments/results/sa/: runs.csv, summary.md and area.png.

    python experiments/run_sa.py
    python experiments/run_sa.py --only c432 c880 --times 1 5
    python experiments/run_sa.py --resume
    python experiments/run_sa.py --replot
"""

import argparse
import csv
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import aig_io      # noqa: E402
import dag_cover   # noqa: E402
import sa          # noqa: E402
import yosys_abc   # noqa: E402
from run_cmsa import (AREA, BASE, CIRCUITS, COLORS, DEFAULT, _num,  # noqa: E402
                      default_columns, gmean, log, yosys_area)

OUT = os.path.join(HERE, "results", "sa")
FIELDS = ["circuit", "ands", "graph_ands", "matches", "method", "area", "delay", "ok",
          "seconds", "build_s", "anneal_s", "moves", "accepted", "t_start", "t_end", "chains"]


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
        log(f"   {method:12s} area {area:8.0f} delay {delay:5d} {'ok' if ok else 'WRONG'} "
            f"{seconds:8.2f} s")

    build = round(prob.build_time, 3)
    add(AREA, gates, outs, y_secs)
    add(DEFAULT, d_gates, d_outs, d_secs)
    add("start", *prob.netlist(start), y_secs + prob.build_time, build_s=build)
    g = dag_cover.greedy(prob)
    add("greedy", *prob.netlist(g["chosen"]), y_secs + prob.build_time + g["extract_time"],
        build_s=build)
    for t in args.times:
        r = sa.anneal(prob, start, time_limit=t, seed=args.seed)
        add(f"SA ({t:g} s)", *prob.netlist(r["chosen"]), y_secs + prob.build_time + r["solve_time"],
            build_s=build, anneal_s=round(r["solve_time"], 3), moves=r["moves"],
            accepted=r["accepted"], t_start=round(r["t_start"], 3), t_end=round(r["t_end"], 3))
    k, t = args.chains, args.chain_time
    for label, randoms in ((f"SA {k}x: Yosys + {k - 1} random ({t:g} s)", k - 1),
                           (f"SA {k}x: Yosys ({t:g} s)", 0)):
        r = sa.parallel_anneal(prob, start, chains=k, random_starts=randoms, time_limit=t,
                               seed=args.seed)
        add(label, *prob.netlist(r["chosen"]), y_secs + prob.build_time + r["solve_time"],
            build_s=build, anneal_s=round(r["solve_time"], 3), moves=r["moves"],
            accepted=r["accepted"], chains=json.dumps(r["chains"]))
    return rows


def write_summary(rows, args):
    methods = list(dict.fromkeys(r["method"] for r in rows))
    circs = list(dict.fromkeys(r["circuit"] for r in rows))
    by = {(r["circuit"], r["method"]): r for r in rows}
    lines = ["# Simulated annealing started from area-oriented Yosys's netlist, against Yosys "
             "and greedy", "",
             "Library: pattern_lib.  Cuts: 5 inputs, at most 24 per node.  SA: one seed "
             f"({args.seed}), time budgets {', '.join(f'{t:g}' for t in args.times)} s; a move "
             "gives one live signal another match (inputs referenced / dereferenced as in "
             "ABC's exact area), Metropolis acceptance, geometric cooling from T0 (average "
             "uphill move of a warm-up accepted with probability 1/2) to T_end (an INV's area "
             "accepted with probability 1/1000) over the budget.  Area and delay recomputed "
             "from pattern_lib, every input at 0; every netlist was simulated against the "
             "circuit.  SA is area-only.  Times in seconds; start / greedy / SA include "
             "Yosys's time and building the problem.", "",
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

        def ratio(k, floor=0.0):
            return gmean([max(by[(c, m)][k], floor) / max(by[(c, BASE)][k], floor)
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
    lines += ["", "## SA runs", "",
              "Moves and accepted moves are summed over the chains of a parallel run; "
              "chains: start area -> final area of each chain.", "",
              "| circuit | method | moves | accepted | moves per second | T0 | T_end | chains |",
              "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["method"].startswith("SA"):
            rate = r["moves"] / r["anneal_s"] if r["anneal_s"] else 0
            chains = ""
            if r.get("chains") not in (None, ""):
                chains = ", ".join(f"{c['from']} {c['start_area']:.0f} -> {c['area']:.0f}"
                                   for c in json.loads(r["chains"]))
            lines.append(f"| {r['circuit']} | {r['method']} | {r['moves']} | {r['accepted']} | "
                         f"{rate:,.0f} | {r.get('t_start', '')} | {r.get('t_end', '')} | {chains} |")
    with open(os.path.join(OUT, "summary.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


def plot(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    methods = [m for m in dict.fromkeys(r["method"] for r in rows)
               if m not in (DEFAULT, "greedy", AREA)]
    singles = [m for m in methods if m.startswith("SA (")]
    if len(methods) > len(COLORS):       # keep the two longest single-chain budgets
        methods = [m for m in methods if m not in singles[:-2]]
    circs = list(dict.fromkeys(r["circuit"] for r in rows))
    by = {(r["circuit"], r["method"]): r for r in rows}
    fig, ax = plt.subplots(figsize=(7.2, 5.4))      # sized for a slide
    n = min(len(methods), len(COLORS))
    for i, m in enumerate(methods[:n]):
        xs, ys = [], []
        for k, c in enumerate(circs):
            if (c, m) in by:
                xs.append(k + (i - (n - 1) / 2) * 0.16)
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
    ap.add_argument("--times", type=float, nargs="+", default=[1.0, 10.0, 30.0],
                    help="SA time budgets in seconds, one run each")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--chains", type=int, default=4, help="chains of the parallel runs")
    ap.add_argument("--chain-time", type=float, default=10.0,
                    help="time budget of each chain of the parallel runs (s)")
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
